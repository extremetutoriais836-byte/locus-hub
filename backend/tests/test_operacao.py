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
