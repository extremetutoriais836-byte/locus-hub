from datetime import date, timedelta

import httpx
import pytest

from app.ifood import analytics


ONTEM = date.today() - timedelta(days=1)
INI = ONTEM - timedelta(days=6)


def test_corpo_valida_antes_de_enviar():
    c = analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["sum"]})
    assert c["filter"]["referenceDate"] == {"gte": f"{INI} 00:00:00", "lte": f"{ONTEM} 23:59:59"}
    with pytest.raises(ValueError):
        analytics.montar_corpo(INI, ONTEM)  # sem agregacao
    with pytest.raises(ValueError):
        analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["sum", "sum"]})  # duplicado
    with pytest.raises(ValueError):
        analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["median"]})
    with pytest.raises(ValueError):
        analytics.montar_corpo(INI, ONTEM, group_by=["cidade"])
    with pytest.raises(ValueError):
        analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["sum"]}, page=0)


def test_periodo_so_ate_ontem():
    with pytest.raises(analytics.ErroVendas):
        analytics.validar_periodo(INI, date.today())
    with pytest.raises(analytics.ErroVendas):
        analytics.validar_periodo(ONTEM, INI)


def test_resumo_bate_com_os_pedidos():
    p = analytics.MockAnalytics()
    r = analytics.resumo(p, "loja-x", INI, ONTEM)
    pedidos = p.pedidos("loja-x", INI, ONTEM)
    conc = [x for x in pedidos if x["orderStatus"] == "CONCLUDED"]
    assert r["pedidos"] == len(conc)
    assert r["faturamento"] == pytest.approx(sum(x["gmv"] for x in conc), abs=0.05)
    assert r["ticket_medio"] == pytest.approx(r["faturamento"] / r["pedidos"], abs=0.01)
    assert sum(r["distribuicoes"]["salesChannel"].values()) == len(conc)
    assert sum(r["distribuicoes"]["orderStatus"].values()) == len(pedidos)


def test_conferencia_homologacao_pagina_e_soma():
    p = analytics.MockAnalytics()
    c = analytics.conferencia_homologacao(p, "loja-x", INI, ONTEM, size=5)
    assert c["paginacao"]["registros_primeira_pagina"] == 5
    assert c["paginacao"]["totalPages"] == -(-c["paginacao"]["totalItems"] // 5)
    pedidos = p.pedidos("loja-x", INI, ONTEM)
    assert c["todas_paginas"]["consolidado"]["pedidos"] == len(pedidos)
    assert c["consolidado"]["pedidos"] <= len(pedidos)
    assert c["todas_paginas"]["concluidos"]["pedidos"] + c["todas_paginas"]["cancelados"]["pedidos"] == len(pedidos)
    assert c["requisicao"]["agg"]["groupBy"]["fields"][0] == "dayOfWeek"


def _cliente(respostas):
    chamadas = []

    def handler(req: httpx.Request):
        chamadas.append(req)
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "tk", "expiresIn": 10800})
        return respostas.pop(0)

    return httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)), chamadas


@pytest.fixture()
def real():
    analytics._token.valor = None

    def fabrica(http):
        a = analytics.IfoodAnalytics(http, dormir=lambda s: None)
        a.client_id, a.client_secret, a.homologacao = "id", "seg", True
        a.chaves = [("id", "seg")]
        return a

    return fabrica


def test_real_retry_em_5xx_e_header_de_homologacao(real):
    ok = {"currentPage": 1, "size": 20, "totalItems": 0, "totalPages": 1, "data": []}
    http, chamadas = _cliente([httpx.Response(503), httpx.Response(429), httpx.Response(200, json=ok)])
    r = real(http).kpis("m1", analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["sum"]}))
    assert r == ok
    kpis = [c for c in chamadas if "kpis" in c.url.path]
    assert len(kpis) == 3
    assert all(c.headers["x-request-homologation"] == "true" for c in kpis)


def test_real_nao_retenta_em_4xx_e_explica(real):
    http, chamadas = _cliente([httpx.Response(403, json={"error": "forbidden"})])
    with pytest.raises(analytics.ErroVendas) as e:
        real(http).kpis("m1", analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["sum"]}))
    assert e.value.status == 403 and "autorizou" in str(e.value)
    assert len([c for c in chamadas if "kpis" in c.url.path]) == 1


def test_real_renova_token_em_401(real):
    ok = {"currentPage": 1, "size": 20, "totalItems": 0, "totalPages": 1, "data": []}
    http, chamadas = _cliente([httpx.Response(401), httpx.Response(200, json=ok)])
    real(http).kpis("m1", analytics.montar_corpo(INI, ONTEM, metrics={"gmv": ["sum"]}))
    assert len([c for c in chamadas if c.url.path.endswith("/oauth/token")]) == 2


def test_token_renova_10_min_antes():
    t = analytics._Token()
    t.valor, t.chave = "x", "id"
    import time
    t.expira_em = time.time() + 9 * 60
    assert not t.valido("id")
    t.expira_em = time.time() + 30 * 60
    assert t.valido("id") and not t.valido("outro")


def test_rota_vendas_respeita_carteira(client, gestor, outro_gestor):
    lojas = client.get("/api/lojas", headers=gestor).json()
    lid = lojas[0]["id"]
    r = client.get(f"/api/lojas/{lid}/vendas", headers=gestor)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["demonstracao"] is True and d["periodo"]["fim"] == ONTEM.isoformat()
    assert client.get(f"/api/lojas/{lid}/vendas", headers=outro_gestor).status_code == 404
    assert client.get(f"/api/lojas/{lid}/vendas?fim={date.today()}", headers=gestor).status_code == 400


def test_rota_homologacao_so_admin(client, admin, gestor):
    assert client.get("/api/homologacao/bi?merchant_id=abc-123-def", headers=gestor).status_code == 403
    r = client.get("/api/homologacao/bi?merchant_id=abcdef12-3456", headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["conferencia"]["paginacao"]["totalItems"] >= 1
    assert client.get("/api/homologacao/bi", headers=admin).status_code == 400


def test_homologacao_tenta_bi_e_depois_app_de_teste(monkeypatch):
    import dataclasses
    import httpx
    from app.ifood import analytics as a
    base = dataclasses.replace(a.settings, ifood_bi_client_id="bi-prod", ifood_bi_client_secret="s-prod",
                               ifood_client_id=" teste-c ", ifood_client_secret="s-teste")
    pedidos = []

    def resp(req):
        if req.url.path.endswith("/token"):
            corpo = dict(httpx.QueryParams(req.content.decode()))
            pedidos.append(corpo["clientId"])
            if corpo["clientId"] == "bi-prod":
                return httpx.Response(403, json={"error": {"message": "No permissions granted to client"}})
            return httpx.Response(200, json={"accessToken": "tk", "expiresIn": 10800})
        return httpx.Response(200, json={"data": []})

    monkeypatch.setattr(a, "_token", a._Token())
    monkeypatch.setattr(a, "settings", dataclasses.replace(base, ifood_bi_homologacao=True))
    p = a.IfoodAnalytics(httpx.Client(base_url=a.BASE_URL, transport=httpx.MockTransport(resp)))
    assert p._token() == "tk"
    assert pedidos == ["bi-prod", "teste-c"]
    monkeypatch.setattr(a, "settings", dataclasses.replace(base, ifood_bi_homologacao=False))
    assert a.IfoodAnalytics().chaves == [("bi-prod", "s-prod")]
