import httpx
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.ifood import client as cli
from app.ifood.payload import ItemInvalido, montar_item_novo
from app.models import MockCatalogoRemoto


def _loja(client, gestor):
    return next(l for l in client.get("/api/lojas", headers=gestor).json() if l["status_conexao"] == "conectada")


def test_payload_novo_valida_e_gera_uuid():
    p = montar_item_novo(categoria_id="c1", nome="X-Burger", preco=25, complementos=[
        {"nome": "Bebida", "min": 0, "max": 1, "opcoes": [{"nome": "Coca", "preco": 6}, {"nome": "Suco", "preco": 7}]},
        {"nome": "Extras", "min": 0, "max": 3, "opcoes": [{"nome": "Bacon", "preco": 4}]},
    ], canais=[{"contexto": "WHITELABEL", "preco": 28}, {"contexto": "INDOOR", "status": "UNAVAILABLE"}],
        horarios=[{"dias": ["monday", "friday"], "inicio": "11:00", "fim": "15:00"}])
    import uuid
    uuid.UUID(p["item"]["id"], version=4)
    assert len(p["optionGroups"]) == 2 and len(p["options"]) == 3
    assert p["item"]["contextModifiers"][0] == {"catalogContext": "WHITELABEL", "price": {"value": 28.0}}
    assert p["item"]["shifts"][0]["monday"] and not p["item"]["shifts"][0]["sunday"]
    assert all(o["productId"] in {x["id"] for x in p["products"]} for o in p["options"])
    for ruim in (dict(nome="x" * 101, preco=1), dict(nome="ok", preco=0), dict(nome="", preco=3),
                 dict(nome="ok", preco=3, descricao="d" * 501),
                 dict(nome="ok", preco=3, complementos=[{"nome": "g", "min": 2, "max": 1, "opcoes": [{"nome": "a"}]}]),
                 dict(nome="ok", preco=3, horarios=[{"dias": ["monday"], "inicio": "18:00", "fim": "10:00"}])):
        with pytest.raises(ItemInvalido):
            montar_item_novo(categoria_id="c1", **ruim)


def test_criar_categoria_e_item_com_complementos(client, gestor):
    loja = _loja(client, gestor)
    r = client.post(f"/api/lojas/{loja['id']}/categorias", json={"nome": "Lançamentos"}, headers=gestor)
    assert r.status_code == 201, r.text
    cat = r.json()
    assert client.post(f"/api/lojas/{loja['id']}/categorias", json={"nome": "Lançamentos"}, headers=gestor).status_code == 409
    corpo = {"categoria_id": cat["id"], "nome": "Açaí 700ml “especial”", "descricao": "Com granola & mel", "preco": 32.9,
             "complementos": [{"nome": "Frutas", "min": 1, "max": 2, "opcoes": [{"nome": "Banana", "preco": 0}, {"nome": "Morango", "preco": 3}]},
                              {"nome": "Coberturas", "min": 0, "max": 1, "opcoes": [{"nome": "Leite condensado", "preco": 2}]}],
             "canais": [{"contexto": "WHITELABEL", "preco": 30.9}], "horarios": [{"dias": ["saturday", "sunday"], "inicio": "14:00", "fim": "22:00"}]}
    r = client.post(f"/api/lojas/{loja['id']}/itens", json=corpo, headers=gestor)
    assert r.status_code == 201, r.text
    it = r.json()
    assert it["nome"] == "Açaí 700ml “especial”" and len(it["complementos"]) == 2 and it["canais"] == ["WHITELABEL"]
    remoto = SessionLocal().scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == it["ifood_id"])).payload
    assert remoto["item"]["shifts"][0]["saturday"] and len(remoto["options"]) == 3
    cardapio = client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()
    assert any(i["id"] == it["id"] for c in cardapio["categorias"] for i in c["itens"])
    # mesmo codigo do PDV -> CONFLICT com mensagem clara
    r = client.post(f"/api/lojas/{loja['id']}/itens", json={**corpo, "codigo": it["codigo"]}, headers=gestor)
    assert r.status_code == 502 and "código do PDV" in r.json()["detail"]["erro"]
    # dado invalido nunca sai do painel
    r = client.post(f"/api/lojas/{loja['id']}/itens", json={**corpo, "nome": "x" * 120}, headers=gestor)
    assert r.status_code == 422 and "100" in r.json()["detail"]


def test_canais_e_horario_preservam_complementos(client, gestor):
    loja = _loja(client, gestor)
    cat = client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()["categorias"][0]
    it = cat["itens"][0]
    antes = SessionLocal().scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == it["ifood_id"])).payload
    r = client.put(f"/api/itens/{it['id']}/canais", json={"canais": [{"contexto": "INDOOR", "preco": 9.9, "status": "UNAVAILABLE"}]}, headers=gestor)
    assert r.status_code == 200, r.text
    d = SessionLocal().scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == it["ifood_id"])).payload
    indoor = next(m for m in d["item"]["contextModifiers"] if m["catalogContext"] == "INDOOR")
    assert indoor["price"]["value"] == 9.9 and indoor["status"] == "UNAVAILABLE"
    r = client.put(f"/api/itens/{it['id']}/canais", json={"horarios": [{"dias": ["monday"], "inicio": "08:00", "fim": "12:00"}]}, headers=gestor)
    assert r.status_code == 200, r.text
    d = SessionLocal().scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == it["ifood_id"])).payload
    assert d["item"]["shifts"][0]["startTime"] == "08:00"
    assert d["optionGroups"] == antes["optionGroups"] and d["options"] == antes["options"]
    assert r.json()["horarios"][0]["dias"] == ["monday"]


def test_lote_real_em_paralelo_um_item_por_chamada(monkeypatch):
    vistos = []

    def handler(req: httpx.Request):
        if req.url.path.endswith("/oauth/token"):
            return httpx.Response(200, json={"accessToken": "t", "expiresIn": 10800})
        vistos.append(req.read())
        return httpx.Response(202)

    cli._token_cache.token = None
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    c = cli.IfoodCatalogo(httpx.Client(base_url="https://x", transport=httpx.MockTransport(handler)))
    c.atualizar_preco_lote("m", [(f"i{n}", 10 + n) for n in range(120)])
    assert len(vistos) == 120 and all(b.startswith(b"{") for b in vistos)


def test_erro_do_ifood_vira_mensagem_clara():
    e = cli._erro_da_resposta("PUT", "/items", httpx.Response(400, json={"error": {"code": "VALIDATION_ERROR", "message": "name too long"}}))
    assert e.codigo == "VALIDATION_ERROR" and "name too long" in e.amigavel
    assert "PDV" in cli.ErroIfood("x", 409, "CONFLICT").amigavel
    assert "não encontrou" in cli.ErroIfood("x", 404).amigavel


def test_loja_de_teste_entra_no_painel(client, admin):
    r = client.post("/api/homologacao/loja-teste", json={"merchant_id": "11111111-2222-4333-8444-555555555555"}, headers=admin)
    assert r.status_code == 200, r.text
    l = client.get(f"/api/lojas/{r.json()['loja_id']}", headers=admin).json()
    assert l["status_conexao"] == "conectada"
