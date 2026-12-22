import httpx
import pytest

from app.ifood import merchant as m
from app.ifood.client import ErroIfood, IfoodCatalogo


def _loja(client, gestor):
    return next(l for l in client.get("/api/lojas", headers=gestor).json() if l["status_conexao"] == "conectada")


def test_validar_turnos():
    m.validar_turnos([{"dayOfWeek": "MONDAY", "start": "08:00:00", "duration": 240},
                      {"dayOfWeek": "MONDAY", "start": "18:00:00", "duration": 300}])
    ruins = [
        [],
        [{"dayOfWeek": "MONDAY", "start": "08:00:00", "duration": 600}, {"dayOfWeek": "MONDAY", "start": "12:00:00", "duration": 60}],
        [{"dayOfWeek": "SUNDAY", "start": "22:00:00", "duration": 240}, {"dayOfWeek": "MONDAY", "start": "01:00:00", "duration": 60}],
        [{"dayOfWeek": "FUNDAY", "start": "08:00:00", "duration": 60}],
        [{"dayOfWeek": "MONDAY", "start": "25:00:00", "duration": 60}],
        [{"dayOfWeek": "MONDAY", "start": "08:00:00", "duration": 0}],
    ]
    for t in ruins:
        with pytest.raises(m.DadoInvalido):
            m.validar_turnos(t)


def test_pausas_e_horarios_pelo_painel(client, gestor):
    loja = _loja(client, gestor)
    base = f"/api/lojas/{loja['id']}"
    op = client.get(f"{base}/operacao", headers=gestor).json()
    assert op["pausas"] == [] and len(op["horarios"]) == 7
    r = client.post(f"{base}/pausas", json={"motivo": "Falta de entregador", "minutos": 30}, headers=gestor)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    # sobreposicao -> mensagem clara (409 InterruptionOverlap do iFood)
    r = client.post(f"{base}/pausas", json={"motivo": "Outra", "minutos": 10}, headers=gestor)
    assert r.status_code == 502 and r.json()["detail"]["codigo"] == "InterruptionOverlap"
    assert client.post(f"{base}/pausas", json={"motivo": "x", "minutos": 8 * 24 * 60}, headers=gestor).status_code == 422
    assert [p["id"] for p in client.get(f"{base}/operacao", headers=gestor).json()["pausas"]] == [pid]
    assert client.delete(f"{base}/pausas/{pid}", headers=gestor).status_code == 204
    assert client.get(f"{base}/operacao", headers=gestor).json()["pausas"] == []
    # horarios: dois turnos e um que passa da meia-noite
    turnos = [{"dia": "MONDAY", "inicio": "11:00", "fim": "15:00"}, {"dia": "MONDAY", "inicio": "18:00", "fim": "02:00"}]
    r = client.put(f"{base}/horarios", json={"turnos": turnos}, headers=gestor)
    assert r.status_code == 200, r.text
    assert [(h["inicio"], h["fim"], h["duracao"]) for h in r.json()["horarios"]] == [("11:00", "15:00", 240), ("18:00", "02:00", 480)]
    r = client.put(f"{base}/horarios", json={"turnos": turnos + [{"dia": "TUESDAY", "inicio": "01:00", "fim": "03:00"}]}, headers=gestor)
    assert r.status_code == 400 and "sobrepõem" in r.json()["detail"]
    assert client.put(f"{base}/horarios", json={"turnos": []}, headers=gestor).status_code == 400
    # o cardapio nao ve as linhas de operacao do mock
    cardapio = client.get(f"{base}/cardapio", headers=gestor).json()
    assert all(i.get("ifood_id") and not str(i["ifood_id"]).startswith("_merchant") for c in cardapio["categorias"] for i in c["itens"])


def test_ifood_merchant_chama_endpoints_oficiais(monkeypatch):
    chamadas = []

    def h(req: httpx.Request):
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "t", "expiresIn": 10800})
        chamadas.append((req.method, req.url.path, req.content.decode()))
        if req.method == "POST":
            return httpx.Response(409, json={"code": "InterruptionOverlap", "message": "overlap"})
        if req.url.path.endswith("/opening-hours") and req.method == "GET":
            return httpx.Response(200, json=[{"shifts": [{"id": "s1", "dayOfWeek": "MONDAY", "start": "09:00:00", "duration": 360}]}])
        if req.method == "PUT":
            return httpx.Response(201, json={"storeId": "m1", "shifts": [{"id": "s2", "dayOfWeek": "FRIDAY", "start": "10:00:00", "duration": 60}]})
        return httpx.Response(204)

    from app.ifood import client as cli
    cli._token_cache.token = None
    base = IfoodCatalogo(httpx.Client(base_url=cli.BASE_URL, transport=httpx.MockTransport(h)))
    im = m.IfoodMerchant(base)
    assert im.ler_horarios("m1")[0]["duration"] == 360
    assert im.salvar_horarios("m1", [{"dayOfWeek": "FRIDAY", "start": "10:00", "duration": 60}])[0]["id"] == "s2"
    assert '"storeId":"m1"' in chamadas[-1][2].replace(" ", "") and '"start":"10:00:00"' in chamadas[-1][2].replace(" ", "")
    from datetime import datetime, timedelta, timezone
    agora = datetime.now(timezone.utc)
    with pytest.raises(ErroIfood) as e:
        im.criar_pausa("m1", "teste", agora, agora + timedelta(minutes=5))
    assert e.value.codigo == "InterruptionOverlap" and "Já existe uma pausa" in m.mensagem(e.value)
    assert sum(1 for c in chamadas if c[0] == "POST") == 1  # POST nao repete
    im.remover_pausa("m1", "p1")
    assert chamadas[-1][:2] == ("DELETE", "/merchant/v1.0/merchants/m1/interruptions/p1")
    cli._token_cache.token = None


PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def test_cenarios_do_catalogo_foto_e_complemento(client, gestor):
    loja = _loja(client, gestor)
    base = f"/api/lojas/{loja['id']}"
    cat = client.post(f"{base}/categorias", json={"nome": "Teste Homologação"}, headers=gestor).json()
    assert client.post(f"{base}/imagens", json={"imagem": "data:image/gif;base64," + "A" * 40}, headers=gestor).status_code == 422
    r = client.post(f"{base}/imagens", json={"imagem": PNG}, headers=gestor)
    assert r.status_code == 201, r.text
    foto = r.json()["imagem"]
    corpo = {"categoria_id": cat["id"], "nome": "Produto Teste", "preco": 20, "status": "AVAILABLE", "imagem": foto,
             "complementos": [{"nome": "Adicionais", "min": 0, "max": 2, "opcoes": [
                 {"nome": "Bacon", "preco": 4, "status": "AVAILABLE", "imagem": foto},
                 {"nome": "Queijo", "preco": 3, "status": "AVAILABLE", "imagem": foto}]}]}
    it = client.post(f"{base}/itens", json=corpo, headers=gestor).json()
    assert it["tem_foto"] and [o["nome"] for o in it["complementos"][0]["itens"]] == ["Bacon", "Queijo"]
    assert all(o["tem_foto"] for o in it["complementos"][0]["itens"])
    segundo = it["complementos"][0]["itens"][1]["id"]
    # cenario 3: nome, foto, preco e pausa do complemento
    r = client.patch(f"/api/itens/{it['id']}/opcoes/{segundo}", json={"nome": "Queijo extra", "imagem": "mock/x/nova.jpg", "preco": 5.5, "status": "UNAVAILABLE"}, headers=gestor)
    assert r.status_code == 200, r.text
    op = r.json()["complementos"][0]["itens"][1]
    assert (op["nome"], op["preco"], op["status"]) == ("Queijo extra", 5.5, "UNAVAILABLE")
    assert r.json()["complementos"][0]["itens"][0]["nome"] == "Bacon"  # o outro complemento segue intacto
    from sqlalchemy import select
    from app.db import SessionLocal
    from app.models import MockCatalogoRemoto
    remoto = SessionLocal().scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == it["ifood_id"])).payload
    rop = next(o for o in remoto["options"] if o["id"] == segundo)
    assert rop["price"]["value"] == 5.5 and rop["status"] == "UNAVAILABLE"
    assert next(p for p in remoto["products"] if p["id"] == rop["productId"])["imagePath"] == "mock/x/nova.jpg"
    # item: nova foto pelo PUT preservando complementos
    r = client.patch(f"/api/itens/{it['id']}", json={"imagem": "mock/x/item2.jpg", "nome": "Produto Teste 2"}, headers=gestor)
    assert r.status_code == 200 and r.json()["nome"] == "Produto Teste 2" and len(r.json()["complementos"][0]["itens"]) == 2
    assert client.patch(f"/api/itens/{it['id']}/opcoes/nao-existe", json={"preco": 1}, headers=gestor).status_code == 404


def test_detalhe_da_loja_e_app(client, gestor, admin):
    loja = _loja(client, gestor)
    d = client.get(f"/api/lojas/{loja['id']}/ifood-detalhe", headers=gestor).json()
    assert d["nome"] == loja["nome"] and d["operacoes"][0]["nome"] == "Entrega"
    assert client.get("/api/homologacao/app", headers=gestor).status_code == 403
    a = client.get("/api/homologacao/app", headers=admin).json()
    assert set(a) == {"client_id", "catalogo"}


def test_ifood_catalogo_fotos_e_opcoes_nos_endpoints_oficiais():
    chamadas = []

    def h(req: httpx.Request):
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "t", "expiresIn": 10800})
        chamadas.append((req.method, req.url.path, req.content.decode()))
        if req.url.path.endswith("/image/upload"):
            return httpx.Response(200, json={"imagePath": "m1/202612221200_abc.jpg"})
        return httpx.Response(200, json={})

    from app.ifood import client as cli
    cli._token_cache.token = None
    c = IfoodCatalogo(httpx.Client(base_url=cli.BASE_URL, transport=httpx.MockTransport(h)))
    assert c.enviar_imagem("m1", PNG) == "m1/202612221200_abc.jpg"
    c.atualizar_preco_opcao("m1", "op1", 7)
    c.atualizar_status_opcao("m1", "op1", "UNAVAILABLE")
    assert [x[1] for x in chamadas] == ["/catalog/v2.0/merchants/m1/image/upload", "/catalog/v2.0/merchants/m1/options/price",
                                        "/catalog/v2.0/merchants/m1/options/status"]
    assert '"optionId":"op1"' in chamadas[1][2].replace(" ", "") and '"value":7.0' in chamadas[1][2].replace(" ", "")
    cli._token_cache.token = None


def test_novo_grupo_em_item_existente(client, gestor):
    loja = _loja(client, gestor)
    base = f"/api/lojas/{loja['id']}"
    cat = client.post(f"{base}/categorias", json={"nome": "Grupo depois"}, headers=gestor).json()
    it = client.post(f"{base}/itens", json={"categoria_id": cat["id"], "nome": "Item sem grupo", "preco": 10}, headers=gestor).json()
    assert it["complementos"] == []
    g = {"nome": "Extras", "min": 0, "max": 2, "opcoes": [{"nome": "Ovo", "preco": 2, "imagem": "mock/a.jpg"}, {"nome": "Cebola", "preco": 1}]}
    r = client.post(f"/api/itens/{it['id']}/grupos", json=g, headers=gestor)
    assert r.status_code == 200, r.text
    assert [o["nome"] for o in r.json()["complementos"][0]["itens"]] == ["Ovo", "Cebola"]
    assert r.json()["complementos"][0]["itens"][0]["tem_foto"]
    assert client.post(f"/api/itens/{it['id']}/grupos", json={**g, "min": 5}, headers=gestor).status_code == 422


def test_ifood_cria_categoria_dentro_do_catalogo():
    chamadas = []

    def h(req: httpx.Request):
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "t", "expiresIn": 10800})
        chamadas.append((req.method, req.url.path))
        if req.url.path.endswith("/catalogs"):
            return httpx.Response(200, json=[{"catalogId": "cat9", "context": ["DEFAULT"]}])
        return httpx.Response(201, json={"id": "c1", "name": "Teste Homologação"})

    from app.ifood import client as cli
    cli._token_cache.token = None
    c = IfoodCatalogo(httpx.Client(base_url=cli.BASE_URL, transport=httpx.MockTransport(h)))
    assert c.criar_categoria("m1", "Teste Homologação") == "c1"
    assert chamadas == [("GET", "/catalog/v2.0/merchants/m1/catalogs"),
                        ("POST", "/catalog/v2.0/merchants/m1/catalogs/cat9/categories")]
    cli._token_cache.token = None


def test_remover_pausa_recem_criada_espera_o_ifood(monkeypatch):
    respostas = [409, 409, 204]
    chamadas = []

    def h(req: httpx.Request):
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "t", "expiresIn": 10800})
        chamadas.append(req.method)
        st = respostas.pop(0)
        if st == 409:
            return httpx.Response(409, json={"error": {"code": "RecentlyCreatedInterruption", "message": "recently created"}})
        return httpx.Response(204)

    from app.ifood import client as cli
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    cli._token_cache.token = None
    im = m.IfoodMerchant(IfoodCatalogo(httpx.Client(base_url=cli.BASE_URL, transport=httpx.MockTransport(h))))
    im.remover_pausa("m1", "p1")
    assert chamadas == ["DELETE", "DELETE", "DELETE"]
    # se continuar recusando, a mensagem explica o que fazer
    respostas[:] = [409] * 4
    with pytest.raises(ErroIfood) as e:
        im.remover_pausa("m1", "p1")
    assert "alguns segundos" in m.mensagem(e.value)
    cli._token_cache.token = None
