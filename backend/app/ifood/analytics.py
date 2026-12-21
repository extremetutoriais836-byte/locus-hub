"""Vendas do iFood (modulo Analytics, categoria BI).

API: POST https://merchant-api.ifood.com.br/analytics/v1.0/merchants/{merchantId}/orders/kpis
Dados sempre agregados por loja/dia e fechados ate o dia anterior (D-1).

Dois providers com a mesma interface `kpis(merchant_id, corpo) -> resposta`:
- MockAnalytics: gera pedidos ficticios deterministicos por loja/dia e agrega com as
  mesmas regras da API (groupBy, metrics, terms, filtros e paginacao). Serve para a
  demonstracao e para os testes.
- IfoodAnalytics: API oficial, com renovacao do token 10 min antes de vencer, retry com
  backoff exponencial so em 429/5xx e mensagens claras para cada erro.

Homologacao: com IFOOD_BI_HOMOLOGACAO=1 toda chamada leva o header
`x-request-homologation: true`, e o iFood devolve um payload padrao da loja de teste.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import random
import time
from datetime import date, datetime, timedelta
from typing import Any, Protocol

import httpx

from ..config import settings
from .client import HEADERS_PADRAO

log = logging.getLogger("locus_hub.vendas")

BASE_URL = "https://merchant-api.ifood.com.br"
# Renova o token entre 5 e 10 min antes de vencer, como pede a homologacao.
TOKEN_MARGEM_S = 600
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_TENTATIVAS = 4
TAMANHO_PAGINA = 100

GROUP_BY_ACEITOS = {
    "salesChannel", "deliveredBy", "category", "dayOfWeek", "customerFirstOrderInMerchant",
    "orderCreationHour", "orderStatus", "paymentMethod", "merchantId", "merchantShortId",
    "cancellationCode", "cancellationOrigin", "cancellationStage", "cancellationReason",
}
TERMS_ACEITOS = GROUP_BY_ACEITOS | {"orderWithHits"}
METRICAS_ACEITAS = {"gmv", "gmvWithoutDelivery", "netDeliveryFee", "paymentTotalValue", "paymentGrossValue", "refundedTotalValue"}
FUNCOES_METRICA = {"sum", "avg", "min", "max"}
FUNCOES_TERMO = {"count", "cardinality"}


class ErroVendas(RuntimeError):
    """Erro com mensagem pronta para o usuario do painel."""

    def __init__(self, msg: str, status: int | None = None):
        super().__init__(msg)
        self.status = status


# ---------------------------------------------------------------------------
# Corpo da requisicao: validado antes de sair, para nunca mandar payload invalido.
# ---------------------------------------------------------------------------


def _fmt(d: date, fim: bool) -> str:
    return f"{d.isoformat()} {'23:59:59' if fim else '00:00:00'}"


def validar_periodo(inicio: date, fim: date, hoje: date | None = None) -> None:
    hoje = hoje or date.today()
    if inicio > fim:
        raise ErroVendas("A data de início precisa ser antes da data de fim.", 400)
    if fim >= hoje:
        raise ErroVendas("O iFood só fecha os números até ontem. Escolha uma data de fim até ontem.", 400)
    if (fim - inicio).days > 365:
        raise ErroVendas("Escolha um período de até 1 ano.", 400)


def montar_corpo(
    inicio: date,
    fim: date,
    *,
    metrics: dict[str, list[str]] | None = None,
    group_by: list[str] | None = None,
    terms: dict[str, list[str]] | None = None,
    filtros: dict[str, list[str]] | None = None,
    page: int = 1,
    size: int = TAMANHO_PAGINA,
    ordem: str | None = None,
) -> dict[str, Any]:
    agg: dict[str, Any] = {}
    for nome, funcs in (metrics or {}).items():
        if nome not in METRICAS_ACEITAS:
            raise ValueError(f"métrica desconhecida: {nome}")
        if not funcs or len(set(funcs)) != len(funcs) or not set(funcs) <= FUNCOES_METRICA:
            raise ValueError(f"funções inválidas para {nome}: {funcs}")
    for nome, funcs in (terms or {}).items():
        if nome not in TERMS_ACEITOS:
            raise ValueError(f"termo desconhecido: {nome}")
        if not funcs or len(set(funcs)) != len(funcs) or not set(funcs) <= FUNCOES_TERMO:
            raise ValueError(f"funções inválidas para {nome}: {funcs}")
    if group_by:
        if len(set(group_by)) != len(group_by) or not set(group_by) <= GROUP_BY_ACEITOS:
            raise ValueError(f"groupBy inválido: {group_by}")
        agg["groupBy"] = {"fields": list(group_by)}
    if metrics:
        agg["metrics"] = {k: list(v) for k, v in metrics.items()}
    if terms:
        agg["terms"] = {k: list(v) for k, v in terms.items()}
    if not agg:
        raise ValueError("a consulta precisa de ao menos uma agregação")
    if not (1 <= page <= 1000 and 1 <= size <= 10000):
        raise ValueError("paginação fora do limite (page 1-1000, size 1-10000)")
    corpo: dict[str, Any] = {
        "agg": agg,
        "filter": {"referenceDate": {"gte": _fmt(inicio, False), "lte": _fmt(fim, True)}, **(filtros or {})},
        "page": page,
        "size": size,
    }
    if ordem:
        corpo["sort"] = {"groupByKey": ordem}
    return corpo


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


class ProviderVendas(Protocol):
    def kpis(self, merchant_id: str, corpo: dict[str, Any]) -> dict[str, Any]: ...


_CANAIS = [("IFOOD", 0.9), ("DIGITAL_CATALOG", 0.1)]
_LOGISTICA = [("IFOOD_DELIVERY", 0.7), ("MERCHANT_DELIVERY", 0.3)]
_PAGAMENTO = [("CREDIT", 0.45), ("PIX", 0.25), ("DEBIT", 0.12), ("MEAL_VOUCHER", 0.1), ("CASH", 0.08)]
_HORAS = [(11, 6), (12, 10), (13, 6), (14, 2), (17, 2), (18, 7), (19, 12), (20, 12), (21, 8), (22, 4)]


def _sortear(rng: random.Random, opcoes):
    return rng.choices([o[0] for o in opcoes], weights=[o[1] for o in opcoes])[0]


def _parse_data(s: str) -> datetime:
    return datetime.fromisoformat(s) if " " in s or "T" in s else datetime.fromisoformat(s + " 00:00:00")


class MockAnalytics:
    """Pedidos ficticios por loja/dia, agregados com as regras da API."""

    def pedidos(self, merchant_id: str, inicio: date, fim: date) -> list[dict[str, Any]]:
        base = int(hashlib.sha1(merchant_id.encode()).hexdigest()[:8], 16)
        porte = 8 + base % 40
        ticket = 32 + (base >> 8) % 45
        saida = []
        d = inicio
        while d <= fim:
            rng = random.Random(f"{merchant_id}:{d.isoformat()}")
            fator = 1.35 if d.isoweekday() >= 5 else 1.0
            for _ in range(max(0, int(rng.gauss(porte * fator, porte * 0.2)))):
                cancelado = rng.random() < 0.04
                entrega = round(rng.choice([0, 4.99, 5.99, 6.99, 7.99]), 2)
                produtos = round(max(12.0, rng.gauss(ticket, ticket * 0.35)), 2)
                saida.append({
                    "orderStatus": "CANCELLED" if cancelado else "CONCLUDED",
                    "salesChannel": _sortear(rng, _CANAIS),
                    "deliveredBy": _sortear(rng, _LOGISTICA),
                    "paymentMethod": _sortear(rng, _PAGAMENTO),
                    "dayOfWeek": d.isoweekday(),
                    "orderCreationHour": _sortear(rng, _HORAS),
                    "category": "FOOD",
                    "customerFirstOrderInMerchant": rng.random() < 0.22,
                    "orderWithHits": rng.random() < 0.1,
                    "gmv": round(produtos + entrega, 2),
                    "gmvWithoutDelivery": produtos,
                    "netDeliveryFee": entrega,
                    "paymentTotalValue": round(produtos + entrega, 2),
                    "paymentGrossValue": round(produtos + entrega + 0.99, 2),
                    "refundedTotalValue": round(produtos + entrega, 2) if cancelado else 0.0,
                    "_data": d,
                })
            d += timedelta(days=1)
        return saida

    def kpis(self, merchant_id: str, corpo: dict[str, Any]) -> dict[str, Any]:
        f = corpo.get("filter") or {}
        ref = f.get("referenceDate") or {}
        if "gte" not in ref or "lte" not in ref:
            raise ErroVendas("Consulta sem período (filter.referenceDate).", 400)
        inicio, fim = _parse_data(ref["gte"]).date(), _parse_data(ref["lte"]).date()
        if inicio > fim:
            raise ErroVendas("Período inválido: início depois do fim.", 400)
        pedidos = self.pedidos(merchant_id, inicio, fim)
        for campo, chave in (("orderStatus", "orderStatus"), ("salesChannels", "salesChannel"), ("deliveredBy", "deliveredBy")):
            if f.get(campo):
                pedidos = [p for p in pedidos if p[chave] in f[campo]]
        return agregar(pedidos, corpo)


def _metricas(pedidos: list[dict[str, Any]], metrics: dict[str, list[str]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for nome, funcs in metrics.items():
        vals = [p[nome] for p in pedidos]
        r: dict[str, Any] = {}
        for fn in funcs:
            if not vals:
                r[fn] = None
            elif fn == "sum":
                r[fn] = round(sum(vals), 2)
            elif fn == "avg":
                r[fn] = round(sum(vals) / len(vals), 2)
            elif fn == "min":
                r[fn] = min(vals)
            elif fn == "max":
                r[fn] = max(vals)
        out[nome] = r
    return out


def _terms(pedidos: list[dict[str, Any]], terms: dict[str, list[str]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for nome, funcs in terms.items():
        cont: dict[str, int] = {}
        for p in pedidos:
            k = str(p[nome]).lower() if isinstance(p[nome], bool) else str(p[nome])
            cont[k] = cont.get(k, 0) + 1
        r: dict[str, Any] = {}
        if "count" in funcs:
            r["value"] = cont
        if "cardinality" in funcs:
            r["cardinality"] = len(cont)
        out[nome] = r
    return out


def agregar(pedidos: list[dict[str, Any]], corpo: dict[str, Any]) -> dict[str, Any]:
    agg = corpo.get("agg") or {}
    if not any(agg.get(k) for k in ("metrics", "groupBy", "terms", "dateIntervals")):
        raise ErroVendas("Consulta sem agregação.", 400)
    campos = (agg.get("groupBy") or {}).get("fields") or []
    if campos:
        grupos: dict[tuple, list] = {}
        for p in pedidos:
            grupos.setdefault(tuple(p[c] for c in campos), []).append(p)
        chaves = sorted(grupos, key=lambda t: tuple(str(x) for x in t), reverse=(corpo.get("sort") or {}).get("groupByKey") == "desc")
        linhas = []
        for k in chaves:
            ps = grupos[k]
            linha = {"groupByKey": {"count": len(ps), "value": dict(zip(campos, k))}}
            linha.update(_metricas(ps, agg.get("metrics") or {}))
            linha.update(_terms(ps, agg.get("terms") or {}))
            linhas.append(linha)
    else:
        linha = {}
        linha.update(_metricas(pedidos, agg.get("metrics") or {}))
        linha.update(_terms(pedidos, agg.get("terms") or {}))
        linhas = [linha]
    page, size = int(corpo.get("page") or 1), int(corpo.get("size") or 10)
    total = len(linhas)
    return {
        "currentPage": page,
        "size": size,
        "totalItems": total,
        "totalPages": max(1, -(-total // size)),
        "data": linhas[(page - 1) * size: page * size],
    }


class _Token:
    def __init__(self):
        self.valor: str | None = None
        self.expira_em = 0.0
        self.chave = ""

    def valido(self, chave: str) -> bool:
        return self.valor is not None and self.chave == chave and time.time() < self.expira_em - TOKEN_MARGEM_S


_token = _Token()

MENSAGENS = {
    400: "O iFood recusou a consulta por um dado inválido. Confira o período escolhido.",
    401: "O acesso ao iFood expirou ou a chave do app está errada. Avise o administrador.",
    403: "Esta loja ainda não autorizou a Locus a ver as vendas dela no iFood.",
    404: "O iFood não encontrou esta consulta. Avise o administrador.",
    429: "O iFood pediu para esperar um pouco. Tente de novo em 1 minuto.",
}


class IfoodAnalytics:
    def __init__(self, client: httpx.Client | None = None, dormir=time.sleep):
        self.http = client or httpx.Client(base_url=BASE_URL, timeout=30, headers=HEADERS_PADRAO)
        self.dormir = dormir
        self.homologacao = settings.ifood_bi_homologacao
        # Ordem das chaves: app de BI primeiro; na homologacao, se o iFood recusar o
        # token do app de BI ("No permissions granted to client", ainda sem loja
        # autorizada), tenta o app de teste (IFOOD_CLIENT_ID), ligado a loja de teste.
        bi = ((settings.ifood_bi_client_id or "").strip(), (settings.ifood_bi_client_secret or "").strip())
        teste = ((settings.ifood_client_id or "").strip(), (settings.ifood_client_secret or "").strip())
        chaves = [bi, teste] if (self.homologacao or not all(bi)) else [bi]
        self.chaves = [c for i, c in enumerate(chaves) if all(c) and c not in chaves[:i]]
        self.client_id, self.client_secret = self.chaves[0] if self.chaves else ("", "")

    def _token(self) -> str:
        for cid, _ in self.chaves:
            if _token.valido(cid):
                self.client_id = cid
                return _token.valor  # type: ignore[return-value]
        if not self.chaves:
            raise ErroVendas("O app do iFood ainda não foi configurado no Locus Hub. Avise o administrador.", 503)
        ultimo = None
        for cid, segredo in self.chaves:
            r = self.http.post(
                "/authentication/v1.0/oauth/token",
                data={"grantType": "client_credentials", "clientId": cid, "clientSecret": segredo},
            )
            if r.status_code == 200:
                dados = r.json()
                self.client_id = cid
                _token.valor = dados["accessToken"]
                _token.chave = cid
                _token.expira_em = time.time() + int(dados.get("expiresIn", 10800))
                return _token.valor
            log.warning("token iFood recusado para %s...: %s %s", cid[:8], r.status_code, r.text[:300].replace("\n", " "))
            ultimo = r.status_code
        if ultimo == 403:
            raise ErroVendas("O app do iFood ainda não tem permissão em nenhuma loja (só recebe depois de homologado). Avise o administrador.", 403)
        raise ErroVendas("O iFood recusou a chave do app. Avise o administrador.", 401)

    def kpis(self, merchant_id: str, corpo: dict[str, Any]) -> dict[str, Any]:
        caminho = f"/analytics/v1.0/merchants/{merchant_id}/orders/kpis"
        ultimo: httpx.Response | None = None
        renovou = False
        for n in range(MAX_TENTATIVAS):
            h = {"Authorization": f"Bearer {self._token()}", "Content-Type": "application/json"}
            if self.homologacao:
                h["x-request-homologation"] = "true"
            t0 = time.time()
            try:
                ultimo = self.http.post(caminho, json=corpo, headers=h)
            except httpx.TimeoutException:
                log.warning("vendas %s timeout (tentativa %s)", merchant_id, n + 1)
                self.dormir(min(2**n, 8))
                continue
            log.info("vendas %s -> %s em %.0f ms", merchant_id, ultimo.status_code, (time.time() - t0) * 1000)
            if ultimo.status_code == 401 and not renovou:
                _token.valor = None  # token vencido: renova uma vez e repete
                renovou = True
                continue
            if ultimo.status_code in RETRY_STATUS and n < MAX_TENTATIVAS - 1:
                espera = float(ultimo.headers.get("Retry-After") or 0) or min(2**n, 8)
                self.dormir(espera)
                continue
            break
        if ultimo is None:
            raise ErroVendas("O iFood não respondeu a tempo. Tente de novo em instantes.", 504)
        if ultimo.status_code >= 400:
            log.warning("vendas %s erro %s: %s", merchant_id, ultimo.status_code, ultimo.text[:300])
            msg = MENSAGENS.get(ultimo.status_code) or "O iFood está instável agora. Tente de novo em alguns minutos."
            raise ErroVendas(msg, ultimo.status_code)
        return ultimo.json()


def claims_token(token: str) -> dict[str, Any]:
    """Le o conteudo (payload) do token JWT do iFood, sem validar assinatura.

    Serve so para diagnostico: mostra escopos e lojas que o token libera.
    Nunca devolve o token em si."""
    try:
        meio = token.split(".")[1]
        meio += "=" * (-len(meio) % 4)
        dados = json.loads(base64.urlsafe_b64decode(meio))
    except Exception:
        return {"erro": "token em formato desconhecido"}
    return {k: v for k, v in dados.items() if k not in ("jti", "nonce", "sid")}


def diagnostico_token() -> dict[str, Any]:
    """Pega um token com cada chave configurada e mostra o que ele libera."""
    a = IfoodAnalytics()
    saida = []
    for cid, segredo in a.chaves:
        r = a.http.post(
            "/authentication/v1.0/oauth/token",
            data={"grantType": "client_credentials", "clientId": cid, "clientSecret": segredo},
        )
        item: dict[str, Any] = {"app": cid[:8] + "...", "status": r.status_code}
        if r.status_code == 200:
            item["claims"] = claims_token(r.json().get("accessToken", ""))
        else:
            item["resposta"] = r.text[:300]
        saida.append(item)
    return {"homologacao": a.homologacao, "chaves": saida}


def provider_vendas() -> ProviderVendas:
    return IfoodAnalytics() if settings.vendas_provider == "ifood" else MockAnalytics()


# ---------------------------------------------------------------------------
# Leitura para as telas
# ---------------------------------------------------------------------------


def todas_paginas(p: ProviderVendas, merchant_id: str, corpo: dict[str, Any], limite: int = 50) -> tuple[list[dict], dict]:
    """Percorre as paginas. Devolve (linhas, primeira_resposta)."""
    primeira = p.kpis(merchant_id, corpo)
    linhas = list(primeira.get("data") or [])
    for pagina in range(2, min(int(primeira.get("totalPages") or 1), limite) + 1):
        linhas += p.kpis(merchant_id, {**corpo, "page": pagina}).get("data") or []
    return linhas, primeira


def _soma(linhas, metrica, fn="sum") -> float:
    return round(sum(((l.get(metrica) or {}).get(fn) or 0) for l in linhas), 2)


def resumo(p: ProviderVendas, merchant_id: str, inicio: date, fim: date) -> dict[str, Any]:
    # 1) Por status: pedidos e GMV de concluidos e cancelados.
    corpo_status = montar_corpo(inicio, fim, group_by=["orderStatus"],
                                metrics={"gmv": ["sum", "avg"], "gmvWithoutDelivery": ["sum"]}, ordem="asc")
    por_status, _ = todas_paginas(p, merchant_id, corpo_status)
    st = {(l.get("groupByKey") or {}).get("value", {}).get("orderStatus"): l for l in por_status}
    conc, canc = st.get("CONCLUDED") or {}, st.get("CANCELLED") or {}
    n_conc = int((conc.get("groupByKey") or {}).get("count") or 0)
    n_canc = int((canc.get("groupByKey") or {}).get("count") or 0)
    gmv = _soma([conc], "gmv")
    # 2) Distribuicoes dos pedidos concluidos.
    corpo_dist = montar_corpo(inicio, fim, filtros={"orderStatus": ["CONCLUDED"]}, terms={
        "salesChannel": ["count"], "paymentMethod": ["count"], "deliveredBy": ["count"],
        "dayOfWeek": ["count"], "orderCreationHour": ["count"],
    })
    dist_linhas, _ = todas_paginas(p, merchant_id, corpo_dist)
    dist: dict[str, dict[str, int]] = {}
    for l in dist_linhas:
        for campo in ("salesChannel", "paymentMethod", "deliveredBy", "dayOfWeek", "orderCreationHour"):
            for k, v in ((l.get(campo) or {}).get("value") or {}).items():
                dist.setdefault(campo, {})
                dist[campo][k] = dist[campo].get(k, 0) + int(v)
    # Distribuicao por status (concluidos x cancelados).
    dist["orderStatus"] = {k: int((l.get("groupByKey") or {}).get("count") or 0) for k, l in st.items() if k}
    total = n_conc + n_canc
    return {
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "dados_ate": (date.today() - timedelta(days=1)).isoformat(),
        "faturamento": gmv,
        "faturamento_sem_entrega": _soma([conc], "gmvWithoutDelivery"),
        "pedidos": n_conc,
        "ticket_medio": round(gmv / n_conc, 2) if n_conc else None,
        "cancelados": n_canc,
        "valor_cancelado": _soma([canc], "gmv"),
        "taxa_cancelamento": round(n_canc / total, 4) if total else None,
        "distribuicoes": dist,
        "consultado_em": datetime.now().isoformat(timespec="seconds"),
    }


# Corpo do exemplo da documentacao de homologacao (o mesmo que o assistente do iFood espera).
def corpo_homologacao(inicio: date, fim: date, page: int = 1, size: int = 20) -> dict[str, Any]:
    return montar_corpo(
        inicio, fim, page=page, size=size, ordem="desc",
        metrics={"gmv": ["sum"], "gmvWithoutDelivery": ["sum", "avg"]},
        group_by=["dayOfWeek", "orderStatus", "deliveredBy", "paymentMethod", "salesChannel"],
    )


def conferencia_homologacao(p: ProviderVendas, merchant_id: str, inicio: date, fim: date, size: int = 20) -> dict[str, Any]:
    """Numeros que o assistente de homologacao do BI pede, lidos do payload."""
    corpo = corpo_homologacao(inicio, fim, size=size)
    linhas, primeira = todas_paginas(p, merchant_id, corpo)

    def contar(ls):
        return sum(int((l.get("groupByKey") or {}).get("count") or 0) for l in ls)

    def metricas(ls):
        c = [l for l in ls if (l.get("groupByKey") or {}).get("value", {}).get("orderStatus") == "CONCLUDED"]
        x = [l for l in ls if (l.get("groupByKey") or {}).get("value", {}).get("orderStatus") == "CANCELLED"]
        return {
            "concluidos": {"pedidos": contar(c), "gmv": _soma(c, "gmv"), "gmv_sem_entrega": _soma(c, "gmvWithoutDelivery")},
            "cancelados": {"pedidos": contar(x), "gmv": _soma(x, "gmv")},
            "consolidado": {"pedidos": contar(ls), "gmv": _soma(ls, "gmv")},
        }

    # O assistente do iFood confere as metricas so da PRIMEIRA pagina do payload
    # (homologado em 21/12/2026 assim; somar todas as paginas foi rejeitado).
    return {
        "merchant_id": merchant_id,
        "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
        "homologacao": isinstance(p, IfoodAnalytics) and p.homologacao,
        "paginacao": {
            "totalItems": primeira.get("totalItems"),
            "totalPages": primeira.get("totalPages"),
            "registros_primeira_pagina": len(primeira.get("data") or []),
            "size": corpo["size"],
        },
        **metricas(primeira.get("data") or []),
        "todas_paginas": metricas(linhas),
        "requisicao": corpo,
        "primeira_pagina": primeira,
    }
