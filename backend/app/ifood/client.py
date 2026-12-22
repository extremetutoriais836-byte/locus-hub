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
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
import logging
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import MockCatalogoRemoto

log = logging.getLogger("locus_hub.catalogo")
BASE_URL = "https://merchant-api.ifood.com.br"
# O firewall do iFood recusa o agente padrão de bibliotecas Python (python-httpx).
HEADERS_PADRAO = {"User-Agent": "LocusHub/1.0 (+https://locus-hub.vercel.app)", "Accept": "application/json"}
PARALELO = 6  # chamadas simultaneas no lote: 100 itens em poucos segundos sem estourar o rate limit
TOKEN_MARGEM_S = 300
RETRY_STATUS = {429, 500, 502, 503, 504}


class ErroIfood(RuntimeError):
    def __init__(self, msg: str, status: int | None = None, codigo: str = "", detalhe: str = ""):
        super().__init__(msg)
        self.status = status
        self.codigo = codigo  # ex.: CONFLICT, NOT_FOUND, VALIDATION_ERROR
        self.detalhe = detalhe

    @property
    def amigavel(self) -> str:
        return mensagem_amigavel(self)


_POR_CODIGO = {
    "CONFLICT": "Já existe outro item com esse código do PDV nesta loja. Use outro código.",
    "NOT_FOUND": "O iFood não encontrou este item ou categoria. Clique em Atualizar do iFood e tente de novo.",
    "VALIDATION_ERROR": "O iFood recusou algum dado do item",
}
_POR_STATUS = {
    400: "O iFood recusou algum dado do item",
    401: "O acesso ao iFood expirou. Tente de novo; se continuar, avise o administrador.",
    403: "Esta loja não autorizou a Locus a mexer no cardápio dela no iFood.",
    404: _POR_CODIGO["NOT_FOUND"],
    409: _POR_CODIGO["CONFLICT"],
    413: "Alteração grande demais para uma vez só. Divida em partes menores.",
    422: "O iFood recusou pela regra do cardápio (preço, mínimo e máximo dos complementos ou categoria de pizza)",
    429: "O iFood pediu para esperar um pouco. Tente de novo em 1 minuto.",
}


def mensagem_amigavel(e: "ErroIfood") -> str:
    base = _POR_CODIGO.get((e.codigo or "").upper()) or _POR_STATUS.get(e.status or 0)
    if base is None:
        base = "O iFood está instável agora. Tente de novo em alguns minutos." if (e.status or 500) >= 500 else str(e)
    if e.detalhe and base.endswith(("item", "pizza)")):
        return f"{base}: {e.detalhe}"
    return base if base.endswith(".") else base + "."


def _erro_da_resposta(metodo: str, caminho: str, r: "httpx.Response") -> "ErroIfood":
    codigo, detalhe = "", ""
    try:
        d = r.json()
        d = d.get("error", d) if isinstance(d, dict) else {}
        codigo = str(d.get("code") or d.get("error_code") or "")
        detalhe = str(d.get("message") or d.get("details") or "")[:200]
    except Exception:
        pass
    return ErroIfood(f"{metodo} {caminho} -> {r.status_code}: {r.text[:300]}", r.status_code, codigo, detalhe)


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
    # Estoque (Catalogo v2 > Inventory): por PRODUTO. Ao zerar, o iFood pausa o item sozinho.
    def definir_estoque(self, merchant_id: str, estoques: list[tuple[str, int]]) -> None: ...
    def ler_estoque(self, merchant_id: str, product_ids: list[str]) -> dict[str, int | None]: ...
    def remover_estoque(self, merchant_id: str, product_ids: list[str]) -> None: ...
    def criar_categoria(self, merchant_id: str, nome: str) -> str: ...
    def atualizar_canal(self, merchant_id: str, item_id: str, contexto: str, preco: float | None, status: str | None) -> None: ...
    # Fotos e complementos (checklist de homologacao do Catalog, dez/2026)
    def enviar_imagem(self, merchant_id: str, data_url: str) -> str: ...
    def atualizar_preco_opcao(self, merchant_id: str, option_id: str, valor: float) -> None: ...
    def atualizar_status_opcao(self, merchant_id: str, option_id: str, status: str) -> None: ...


# ---------------------------------------------------------------------------
# Provider mock
# ---------------------------------------------------------------------------


ESTOQUE_MOCK = "_estoque_mock"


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
        saida = []
        for l in linhas:
            if "_merchant" in l.payload:
                continue  # pausas e horarios do mock de operacao (ifood/merchant.py)
            if "_categoria" in l.payload:
                continue  # categoria vazia: no iFood real ela nao vem na listagem de itens
            p = copy.deepcopy(l.payload)
            p.pop(ESTOQUE_MOCK, None)  # o estoque nao faz parte do item no iFood real
            saida.append(p)
        return saida

    def _por_produto(self, merchant_id: str, product_id: str) -> MockCatalogoRemoto:
        for l in self.db.scalars(select(MockCatalogoRemoto).where(MockCatalogoRemoto.merchant_id == merchant_id)):
            if (l.payload.get("item") or {}).get("productId") == product_id:
                return l
        raise ErroIfood(f"Produto {product_id} nao existe no iFood", 404)

    def definir_estoque(self, merchant_id: str, estoques: list[tuple[str, int]]) -> None:
        self._checar_falha()
        for pid, qtd in estoques:
            l = self._por_produto(merchant_id, pid)
            l.payload = {**copy.deepcopy(l.payload), ESTOQUE_MOCK: int(qtd)}
        self.db.flush()

    def ler_estoque(self, merchant_id: str, product_ids: list[str]) -> dict[str, int | None]:
        return {pid: self._por_produto(merchant_id, pid).payload.get(ESTOQUE_MOCK) for pid in product_ids}

    def remover_estoque(self, merchant_id: str, product_ids: list[str]) -> None:
        self._checar_falha()
        for pid in product_ids:
            l = self._por_produto(merchant_id, pid)
            p = copy.deepcopy(l.payload)
            p.pop(ESTOQUE_MOCK, None)
            l.payload = p
        self.db.flush()

    def simular_venda(self, merchant_id: str, product_id: str, quantidade: int = 1) -> int | None:
        """So no modo de demonstracao: um cliente comprou. Faz o que o iFood faz com o estoque."""
        l = self._por_produto(merchant_id, product_id)
        p = copy.deepcopy(l.payload)
        if p.get(ESTOQUE_MOCK) is None:
            return None
        p[ESTOQUE_MOCK] = max(0, int(p[ESTOQUE_MOCK]) - quantidade)
        if p[ESTOQUE_MOCK] == 0:
            p["item"]["status"] = "UNAVAILABLE"  # o iFood pausa sozinho quando zera
        l.payload = p
        self.db.flush()
        return p[ESTOQUE_MOCK]

    def put_item(self, merchant_id: str, payload: dict[str, Any]) -> None:
        """Cria ou substitui o item (semantica real do PUT: o que nao veio, sumiu)."""
        self._checar_falha()
        item = payload.get("item") or {}
        for p in payload.get("products") or []:
            if len(p.get("name") or "") > 100 or len(p.get("description") or "") > 500:
                raise ErroIfood("titulo/descricao acima do limite", 400, "VALIDATION_ERROR", "título até 100 e descrição até 500 caracteres")
        if not item.get("categoryId") or not (item.get("price") or {}).get("value"):
            raise ErroIfood("campo obrigatorio", 400, "VALIDATION_ERROR", "categoria e preço são obrigatórios")
        cod = item.get("externalCode")
        for l in self.db.scalars(select(MockCatalogoRemoto).where(MockCatalogoRemoto.merchant_id == merchant_id)):
            outro = (l.payload.get("item") or {})
            if cod and outro.get("externalCode") == cod and outro.get("id") != item["id"]:
                raise ErroIfood("externalCode em uso", 409, "CONFLICT")
        try:
            linha = self._linha(merchant_id, item["id"])
        except ErroIfood:
            cat = self.db.scalar(select(MockCatalogoRemoto).where(
                MockCatalogoRemoto.merchant_id == merchant_id, MockCatalogoRemoto.ifood_id == f"categoria:{item['categoryId']}"))
            existente = next((l for l in self.db.scalars(select(MockCatalogoRemoto).where(MockCatalogoRemoto.merchant_id == merchant_id))
                              if (l.payload.get("item") or {}).get("categoryId") == item["categoryId"]), None)
            if cat is None and existente is None:
                raise ErroIfood("categoria inexistente", 404, "NOT_FOUND")
            nome_cat = (cat.payload["_categoria"]["name"] if cat else (existente.payload.get("category") or {}).get("name", ""))
            linha = MockCatalogoRemoto(merchant_id=merchant_id, ifood_id=item["id"], payload={})
            self.db.add(linha)
            payload = {**payload, "category": {"id": item["categoryId"], "name": nome_cat}}
        else:
            payload = {**payload, "category": linha.payload.get("category") or payload.get("category")}
        linha.payload = copy.deepcopy(payload)
        self.db.flush()

    def criar_categoria(self, merchant_id: str, nome: str) -> str:
        self._checar_falha()
        cid = str(__import__("uuid").uuid4())
        self.db.add(MockCatalogoRemoto(merchant_id=merchant_id, ifood_id=f"categoria:{cid}",
                                       payload={"_categoria": {"id": cid, "name": nome, "status": "AVAILABLE"}}))
        self.db.flush()
        return cid

    def atualizar_canal(self, merchant_id: str, item_id: str, contexto: str, preco: float | None, status: str | None) -> None:
        self._checar_falha()
        linha = self._linha(merchant_id, item_id)
        p = copy.deepcopy(linha.payload)
        mods = p["item"].setdefault("contextModifiers", [])
        m = next((m for m in mods if m.get("catalogContext") == contexto), None)
        if m is None:
            m = {"catalogContext": contexto}
            mods.append(m)
        if preco is not None:
            m["price"] = {"value": round(float(preco), 2)}
        if status is not None:
            m["status"] = status
        linha.payload = p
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

    def enviar_imagem(self, merchant_id: str, data_url: str) -> str:
        self._checar_falha()
        ext = "png" if data_url.startswith("data:image/png") else "jpg"
        return f"mock/{merchant_id}/{uuid.uuid4().hex[:12]}.{ext}"

    def _linha_da_opcao(self, merchant_id: str, option_id: str) -> MockCatalogoRemoto:
        for l in self.db.scalars(select(MockCatalogoRemoto).where(MockCatalogoRemoto.merchant_id == merchant_id)):
            if any(o.get("id") == option_id for o in l.payload.get("options") or []):
                return l
        raise ErroIfood(f"Complemento {option_id} nao existe no iFood", 404, "NOT_FOUND")

    def _mudar_opcao(self, merchant_id: str, option_id: str, campo: str, valor) -> None:
        self._checar_falha()
        linha = self._linha_da_opcao(merchant_id, option_id)
        p = copy.deepcopy(linha.payload)
        for o in p["options"]:
            if o.get("id") == option_id:
                o[campo] = valor
        linha.payload = p
        self.db.flush()

    def atualizar_preco_opcao(self, merchant_id: str, option_id: str, valor: float) -> None:
        self._mudar_opcao(merchant_id, option_id, "price", {"value": round(float(valor), 2)})

    def atualizar_status_opcao(self, merchant_id: str, option_id: str, status: str) -> None:
        self._mudar_opcao(merchant_id, option_id, "status", status)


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
        self.http = client or httpx.Client(base_url=BASE_URL, timeout=20, headers=HEADERS_PADRAO)

    # -- auth --
    def _token(self) -> str:
        if _token_cache.valido():
            return _token_cache.token  # type: ignore[return-value]
        r = self.http.post(
            "/authentication/v1.0/oauth/token",
            data={
                "grantType": "client_credentials",
                "clientId": settings.ifood_client_id.strip(),
                "clientSecret": settings.ifood_client_secret.strip(),
            },
        )
        if r.status_code != 200:
            log.warning("token iFood recusado: %s %s", r.status_code, r.text[:300].replace("\n", " "))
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
            try:
                ultimo = self.http.request(metodo, caminho, headers=h, **kw)
            except httpx.TimeoutException:
                if n == tentativas - 1:
                    raise ErroIfood(f"{metodo} {caminho} -> timeout", 504)
                time.sleep(min(2**n, 8))
                continue
            if ultimo.status_code == 401:
                _token_cache.token = None
                continue
            if ultimo.status_code in RETRY_STATUS and n < tentativas - 1:
                time.sleep(min(2**n, 8))
                continue
            break
        assert ultimo is not None
        if ultimo.status_code >= 400:
            log.warning("catalogo %s %s -> %s", metodo, caminho, ultimo.status_code)
            raise _erro_da_resposta(metodo, caminho, ultimo)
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

    def _em_paralelo(self, chamadas: list[tuple[str, str, dict]]) -> None:
        """Dispara as chamadas com ate PARALELO simultaneas. Falha de uma nao esconde as outras."""
        if not chamadas:
            return
        self._token()  # pega o token uma vez antes de abrir as threads
        erros: list[ErroIfood] = []

        def um(c):
            try:
                self._req(c[0], c[1], json=c[2])
            except ErroIfood as e:
                erros.append(e)

        with ThreadPoolExecutor(max_workers=min(PARALELO, len(chamadas))) as ex:
            list(ex.map(um, chamadas))
        if erros:
            raise erros[0]

    # PATCH /items/price e /items/status recebem UM item por chamada (Endpoints, dez/2026).
    # O lote e feito em paralelo. IFOOD_ITEM_WRITE_LEGACY=1 volta ao envio em lista.
    def atualizar_preco_lote(self, merchant_id: str, precos: list[tuple[str, float]]) -> None:
        caminho = f"/catalog/v2.0/merchants/{merchant_id}/items/price"
        if settings.ifood_item_write_legacy:
            self._req("PATCH", caminho, json=[{"itemId": i, "price": {"value": v}} for i, v in precos])
            return
        self._em_paralelo([("PATCH", caminho, {"itemId": i, "price": {"value": round(float(v), 2)}}) for i, v in precos])

    def atualizar_status_lote(self, merchant_id: str, status: list[tuple[str, str]]) -> None:
        caminho = f"/catalog/v2.0/merchants/{merchant_id}/items/status"
        if settings.ifood_item_write_legacy:
            self._req("PATCH", caminho, json=[{"itemId": i, "status": s} for i, s in status])
            return
        self._em_paralelo([("PATCH", caminho, {"itemId": i, "status": s}) for i, s in status])

    def atualizar_canal(self, merchant_id: str, item_id: str, contexto: str, preco: float | None, status: str | None) -> None:
        base = f"/catalog/v2.0/merchants/{merchant_id}/items"
        if preco is not None:
            self._req("PATCH", f"{base}/price", json={"itemId": item_id, "priceByCatalog": [{"value": round(float(preco), 2), "catalogContext": contexto}]})
        if status is not None:
            self._req("PATCH", f"{base}/status", json={"itemId": item_id, "statusByCatalog": [{"status": status, "catalogContext": contexto}]})

    def criar_categoria(self, merchant_id: str, nome: str) -> str:
        # A categoria nasce dentro de um catálogo: POST /merchants/{id}/catalogs/{catalogId}/categories.
        catalogo = self._catalog_id(merchant_id)
        d = self._req("POST", f"/catalog/v2.0/merchants/{merchant_id}/catalogs/{catalogo}/categories",
                      json={"name": nome, "status": "AVAILABLE", "template": "DEFAULT"}) or {}
        cid = d.get("id") or d.get("categoryId")
        if not cid:
            raise ErroIfood("O iFood não devolveu o código da categoria criada", 502)
        return cid

    # -- fotos e complementos --
    def enviar_imagem(self, merchant_id: str, data_url: str) -> str:
        d = self._req("POST", f"/catalog/v2.0/merchants/{merchant_id}/image/upload", json={"image": data_url}, tentativas=1) or {}
        caminho = d.get("imagePath") or d.get("path")
        if not caminho:
            raise ErroIfood("O iFood não devolveu o endereço da foto", 502)
        return caminho

    def atualizar_preco_opcao(self, merchant_id: str, option_id: str, valor: float) -> None:
        self._req("PATCH", f"/catalog/v2.0/merchants/{merchant_id}/options/price",
                  json={"optionId": option_id, "price": {"value": round(float(valor), 2)}})

    def atualizar_status_opcao(self, merchant_id: str, option_id: str, status: str) -> None:
        self._req("PATCH", f"/catalog/v2.0/merchants/{merchant_id}/options/status", json={"optionId": option_id, "status": status})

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

    # -- estoque (Catalogo v2 > Inventory) --
    # POST /inventory {productId, amount} cria ou sobrescreve; GET /inventory/{productId} le
    # (404 = produto sem controle de estoque); POST /inventory/batchDelete {productIds} remove.
    # O guia de disponibilidade (dez/2026) usa `quantity`; a leitura aceita `quantity` ou `amount`.
    def definir_estoque(self, merchant_id: str, estoques: list[tuple[str, int]]) -> None:
        for pid, qtd in estoques:
            self._req("POST", f"/catalog/v2.0/merchants/{merchant_id}/inventory", json={"productId": pid, "quantity": int(qtd)})

    def ler_estoque(self, merchant_id: str, product_ids: list[str]) -> dict[str, int | None]:
        saida: dict[str, int | None] = {}
        for pid in product_ids:
            try:
                d = self._req("GET", f"/catalog/v2.0/merchants/{merchant_id}/inventory/{pid}") or {}
            except ErroIfood as e:
                if e.status == 404:
                    saida[pid] = None
                    continue
                raise
            v = d.get("amount", d.get("quantity"))
            saida[pid] = int(float(v)) if v not in (None, "") else None
        return saida

    def remover_estoque(self, merchant_id: str, product_ids: list[str]) -> None:
        if product_ids:
            self._req("POST", f"/catalog/v2.0/merchants/{merchant_id}/inventory/batchDelete", json={"productIds": list(product_ids)})


def provider_catalogo(db: Session) -> CatalogoProvider:
    if settings.catalog_provider == "ifood":
        return IfoodCatalogo()
    return MockCatalogo(db)
