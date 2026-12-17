"""Clientes de catalogo/merchant do iFood.

Dois providers com a mesma interface:
- MockCatalogo: le e escreve num "lado iFood" simulado no banco (MockCatalogoRemoto).
  Reproduz o comportamento destrutivo do PUT (substitui o item inteiro), para que os
  testes provem que o payload nao apaga nada.
- IfoodCatalogo: API oficial (merchant-api.ifood.com.br). So funciona depois da
  homologacao; nao foi exercitado contra loja real.

Correcoes herdadas do levantamento de agosto/2026:
1. Cache de token usa o expires_in devolvido pelo iFood (3h), com margem, em vez de
   assumir 6h.
2. Os headers do chamador sao montados UMA vez, fora do laco de retry; o defeito
   antigo fazia `pop` dentro do laco e a partir da 2a tentativa os headers sumiam.
3. Endpoints de escrita de item ficam atras de IFOOD_ITEM_WRITE_LEGACY para voltar
   ao formato antigo sem deploy se a homologacao recusar o novo.
"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import MockCatalogoRemoto

BASE_URL = "https://merchant-api.ifood.com.br"
TOKEN_MARGEM_S = 300
RETRY_STATUS = {429, 500, 502, 503, 504}


class ErroIfood(RuntimeError):
    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


@dataclass
class StatusLoja:
    estado: str  # aberta | fechada_expediente | pausa | pdv_desconectado | penalidade | repasse_bloqueado
    detalhe: str = ""


class CatalogoProvider(Protocol):
    def listar_itens(self, merchant_id: str) -> list[dict[str, Any]]: ...
    def put_item(self, merchant_id: str, payload: dict[str, Any]) -> None: ...
    def atualizar_preco_lote(self, merchant_id: str, precos: list[tuple[str, float]]) -> None: ...
    def atualizar_status_lote(self, merchant_id: str, status: list[tuple[str, str]]) -> None: ...
    def status_loja(self, merchant_id: str) -> StatusLoja | None: ...


# ---------------------------------------------------------------------------
# Provider mock
# ---------------------------------------------------------------------------


class MockCatalogo:
    """Lado iFood simulado. Falhas podem ser forcadas em testes via `falhar_proxima`."""

    falhar_proxima: bool = False

    def __init__(self, db: Session):
        self.db = db

    def _checar_falha(self):
        if MockCatalogo.falhar_proxima:
            MockCatalogo.falhar_proxima = False
            raise ErroIfood("Falha simulada do iFood", 503)

    def _linha(self, merchant_id: str, ifood_id: str) -> MockCatalogoRemoto:
        linha = self.db.scalar(
            select(MockCatalogoRemoto).where(
                MockCatalogoRemoto.merchant_id == merchant_id, MockCatalogoRemoto.ifood_id == ifood_id
            )
        )
        if linha is None:
            raise ErroIfood(f"Item {ifood_id} nao existe no iFood", 404)
        return linha

    def listar_itens(self, merchant_id: str) -> list[dict[str, Any]]:
        linhas = self.db.scalars(select(MockCatalogoRemoto).where(MockCatalogoRemoto.merchant_id == merchant_id))
        return [copy.deepcopy(l.payload) for l in linhas]

    def put_item(self, merchant_id: str, payload: dict[str, Any]) -> None:
        self._checar_falha()
        linha = self._linha(merchant_id, payload["item"]["id"])
        # Semantica real do iFood: SUBSTITUI o item inteiro. O que nao veio, sumiu.
        linha.payload = copy.deepcopy(payload)
        self.db.flush()

    def atualizar_preco_lote(self, merchant_id: str, precos: list[tuple[str, float]]) -> None:
        self._checar_falha()
        for ifood_id, valor in precos:
            linha = self._linha(merchant_id, ifood_id)
            p = copy.deepcopy(linha.payload)
            p["item"].setdefault("price", {})["value"] = round(float(valor), 2)
            linha.payload = p
        self.db.flush()

    def atualizar_status_lote(self, merchant_id: str, status: list[tuple[str, str]]) -> None:
        self._checar_falha()
        for ifood_id, st in status:
            linha = self._linha(merchant_id, ifood_id)
            p = copy.deepcopy(linha.payload)
            p["item"]["status"] = st
            linha.payload = p
        self.db.flush()

    def status_loja(self, merchant_id: str) -> StatusLoja | None:
        return None  # no mock o status de operacao vem do seed


# ---------------------------------------------------------------------------
# Provider real
# ---------------------------------------------------------------------------


class _TokenCache:
    def __init__(self):
        self.token: str | None = None
        self.expira_em: float = 0.0

    def valido(self) -> bool:
        return self.token is not None and time.time() < self.expira_em - TOKEN_MARGEM_S


_token_cache = _TokenCache()

# Mapeamento de estado do merchant status do iFood para o vocabulario do painel.
# Fora do horario NAO e incidente: e expediente encerrado.
_MAPA_STATUS = {
    "CLOSED_BY_OPENING_HOURS": "fechada_expediente",
    "OUT_OF_OPENING_HOURS": "fechada_expediente",
    "PAUSED": "pausa",
    "INTERRUPTION": "pausa",
    "UNAVAILABLE_ORDER_POLLING": "pdv_desconectado",
    "DISCONNECTED": "pdv_desconectado",
    "PENALTY": "penalidade",
    "FINANCIAL_BLOCK": "repasse_bloqueado",
}


class IfoodCatalogo:
    def __init__(self, client: httpx.Client | None = None):
        self.http = client or httpx.Client(base_url=BASE_URL, timeout=20)

    # -- auth --
    def _token(self) -> str:
        if _token_cache.valido():
            return _token_cache.token  # type: ignore[return-value]
        r = self.http.post(
            "/authentication/v1.0/oauth/token",
            data={
                "grantType": "client_credentials",
                "clientId": settings.ifood_client_id,
                "clientSecret": settings.ifood_client_secret,
            },
        )
        if r.status_code != 200:
            raise ErroIfood(f"Falha ao autenticar no iFood ({r.status_code})", r.status_code)
        dados = r.json()
        _token_cache.token = dados["accessToken"]
        _token_cache.expira_em = time.time() + int(dados.get("expiresIn", 10800))
        return _token_cache.token

    def _req(self, metodo: str, caminho: str, *, headers: dict[str, str] | None = None, tentativas: int = 3, **kw):
        # Headers do chamador copiados UMA vez, fora do laco (correcao do defeito do `pop`).
        extra = dict(headers or {})
        ultimo: httpx.Response | None = None
        for n in range(tentativas):
            h = {"Authorization": f"Bearer {self._token()}", **extra}
            ultimo = self.http.request(metodo, caminho, headers=h, **kw)
            if ultimo.status_code == 401:
                _token_cache.token = None
                continue
            if ultimo.status_code in RETRY_STATUS:
                time.sleep(min(2**n, 8))
                continue
            break
        assert ultimo is not None
        if ultimo.status_code >= 400:
            raise ErroIfood(f"{metodo} {caminho} -> {ultimo.status_code}: {ultimo.text[:300]}", ultimo.status_code)
        return ultimo.json() if ultimo.content else None

    # -- catalogo --
    def _catalog_id(self, merchant_id: str) -> str:
        catalogos = self._req("GET", f"/catalog/v2.0/merchants/{merchant_id}/catalogs")
        for c in catalogos or []:
            if c.get("context") in (["DEFAULT"], "DEFAULT") or "DEFAULT" in (c.get("context") or []):
                return c["catalogId"]
        if not catalogos:
            raise ErroIfood("Loja sem catalogo")
        return catalogos[0]["catalogId"]

    def listar_itens(self, merchant_id: str) -> list[dict[str, Any]]:
        cid = self._catalog_id(merchant_id)
        categorias = self._req("GET", f"/catalog/v2.0/merchants/{merchant_id}/catalogs/{cid}/categories")
        saida: list[dict[str, Any]] = []
        for cat in categorias or []:
            dados = self._req("GET", f"/catalog/v2.0/merchants/{merchant_id}/categories/{cat['id']}/items")
            # A resposta traz items, products, optionGroups e options da categoria; montamos
            # um raw completo por item para que o PUT nunca perca complementos.
            produtos = {p["id"]: p for p in dados.get("products", [])}
            grupos = {g["id"]: g for g in dados.get("optionGroups", [])}
            opcoes = dados.get("options", [])
            for item in dados.get("items", []):
                produto = produtos.get(item.get("productId"), {})
                ids_grupos = [g.get("id") for g in produto.get("optionGroups", []) or []]
                gs = [grupos[g] for g in ids_grupos if g in grupos]
                ids_opcoes = {oid for g in gs for oid in g.get("optionIds", [])}
                ops = [o for o in opcoes if o.get("id") in ids_opcoes]
                ids_prod = {produto.get("id")} | {o.get("productId") for o in ops}
                saida.append(
                    {
                        "item": {**item, "categoryId": cat["id"]},
                        "category": {"id": cat["id"], "name": cat.get("name", "")},
                        "products": [produtos[p] for p in ids_prod if p in produtos],
                        "optionGroups": gs,
                        "options": ops,
                    }
                )
        return saida

    def put_item(self, merchant_id: str, payload: dict[str, Any]) -> None:
        corpo = {k: v for k, v in payload.items() if k != "category"}
        self._req("PUT", f"/catalog/v2.0/merchants/{merchant_id}/items", json=corpo)

    def atualizar_preco_lote(self, merchant_id: str, precos: list[tuple[str, float]]) -> None:
        if settings.ifood_item_write_legacy:
            for ifood_id, valor in precos:
                self._req(
                    "PATCH", f"/catalog/v2.0/merchants/{merchant_id}/items/price",
                    json={"itemId": ifood_id, "price": {"value": valor}},
                )
            return
        self._req(
            "PATCH", f"/catalog/v2.0/merchants/{merchant_id}/items/price",
            json=[{"itemId": i, "price": {"value": v}} for i, v in precos],
        )

    def atualizar_status_lote(self, merchant_id: str, status: list[tuple[str, str]]) -> None:
        if settings.ifood_item_write_legacy:
            for ifood_id, st in status:
                self._req(
                    "PATCH", f"/catalog/v2.0/merchants/{merchant_id}/items/status",
                    json={"itemId": ifood_id, "status": st},
                )
            return
        self._req(
            "PATCH", f"/catalog/v2.0/merchants/{merchant_id}/items/status",
            json=[{"itemId": i, "status": s} for i, s in status],
        )

    def status_loja(self, merchant_id: str) -> StatusLoja | None:
        dados = self._req("GET", f"/merchant/v1.0/merchants/{merchant_id}/status")
        for d in dados or []:
            if d.get("operation") != "DELIVERY":
                continue
            if d.get("available"):
                return StatusLoja("aberta")
            motivo = (d.get("state") or "").upper()
            for v in d.get("validations") or []:
                code = (v.get("code") or "").upper()
                if code in _MAPA_STATUS:
                    motivo = code
                    break
            texto = (d.get("message") or {}).get("title", "")
            return StatusLoja(_MAPA_STATUS.get(motivo, "pausa"), texto)
        return None


def provider_catalogo(db: Session) -> CatalogoProvider:
    if settings.catalog_provider == "ifood":
        return IfoodCatalogo()
    return MockCatalogo(db)
