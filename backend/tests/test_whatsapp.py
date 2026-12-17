from sqlalchemy import select

from app.db import SessionLocal
from app.models import Item, Loja, MockCatalogoRemoto, Usuario
from app.whatsapp.interpretar import ItemRef, interpretar

ITENS = [ItemRef(1, "Açaí 300ml", 15.0, "AVAILABLE"), ItemRef(2, "Açaí 500ml", 20.0, "AVAILABLE"),
         ItemRef(3, "Coca-Cola Lata 350ml", 6.0, "AVAILABLE"), ItemRef(4, "X-Bacon", 25.0, "UNAVAILABLE"),
         ItemRef(5, "X-Salada", 22.0, "AVAILABLE")]


def _r(texto):
    e = interpretar(texto, ITENS)
    return e.tipo, [(a["item_id"], a["depois"]) for a in e.acoes]


def test_interpretar_pedidos_comuns():
    assert _r("pausa o açaí 500ml e a coca lata") == ("status", [(2, "UNAVAILABLE"), (3, "UNAVAILABLE")])
    assert _r("pode voltar o x-bacon") == ("status", [(4, "AVAILABLE")])
    assert _r("aumenta o x-salada para 29,90") == ("preco", [(5, 29.9)])
    assert _r("sobe 10% o açaí 300ml e o 500ml") == ("preco", [(1, 16.5), (2, 22.0)])
    assert _r("aumenta 2 reais no x bacon") == ("preco", [(4, 27.0)])
    assert _r("muda o nome do x-salada para X-Salada Especial") == ("nome", [(5, "X-Salada Especial")])
    assert _r("pausar todos os açaí") == ("status", [(1, "UNAVAILABLE"), (2, "UNAVAILABLE")])
    assert _r("bom dia pessoal, tudo certo?")[0] is None


def _loja_do_daniel():
    db = SessionLocal()
    g = db.scalar(select(Usuario).where(Usuario.email == "daniel@locus.local"))
    loja = db.scalar(select(Loja).where(Loja.gestor_id == g.id, Loja.status_conexao == "conectada"))
    item = db.scalar(select(Item).where(Item.loja_id == loja.id, Item.status == "AVAILABLE"))
    return loja.id, item.id, item.nome, item.ifood_id


def test_pedido_so_aplica_depois_de_aprovado(client, gestor, leitura, outro_gestor):
    loja_id, item_id, nome, ifood_id = _loja_do_daniel()
    r = client.post("/api/pedidos/simular", json={"loja_id": loja_id, "texto": f"pausa o {nome} por favor"}, headers=gestor)
    assert r.status_code == 200 and r.json()["criado"], r.text
    p = r.json()["pedido"]
    assert p["estado"] == "pendente" and p["acoes"][0]["item_id"] == item_id
    assert any(m["para"] == "grupo" for m in p["mensagens"])
    db = SessionLocal()
    assert db.get(Item, item_id).status == "AVAILABLE"  # nada mudou ainda

    assert client.post(f"/api/pedidos/{p['id']}/aprovar", headers=leitura).status_code == 403
    assert client.post(f"/api/pedidos/{p['id']}/aprovar", headers=outro_gestor).status_code == 404
    lista = client.get("/api/pedidos", headers=gestor).json()
    assert any(x["id"] == p["id"] for x in lista["itens"]) and lista["pendentes"] >= 1

    r = client.post(f"/api/pedidos/{p['id']}/aprovar", headers=gestor)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "aplicada"
    db = SessionLocal()
    assert db.get(Item, item_id).status == "UNAVAILABLE"
    remoto = db.scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == ifood_id)).payload
    assert remoto["item"]["status"] == "UNAVAILABLE"
    assert client.post(f"/api/pedidos/{p['id']}/aprovar", headers=gestor).status_code == 409


def test_recusar_e_ajustar_antes_de_aprovar(client, gestor):
    loja_id, item_id, nome, _ = _loja_do_daniel()
    p = client.post("/api/pedidos/simular", json={"loja_id": loja_id, "texto": f"aumenta o {nome} para 99,90"}, headers=gestor).json()["pedido"]
    r = client.post(f"/api/pedidos/{p['id']}/recusar", json={"motivo": "Vamos conversar antes"}, headers=gestor)
    assert r.json()["estado"] == "recusada" and "Vamos conversar antes" in r.json()["mensagens"][-1]["texto"]

    p = client.post("/api/pedidos/simular", json={"loja_id": loja_id, "texto": f"aumenta o {nome} para 99,90"}, headers=gestor).json()["pedido"]
    r = client.post(f"/api/pedidos/{p['id']}/aprovar", json={"acoes": [{"tipo": "preco", "item_id": item_id, "depois": 31.5}]}, headers=gestor)
    assert r.status_code == 200 and r.json()["estado"] == "aplicada", r.text
    assert SessionLocal().get(Item, item_id).preco == 31.5


def test_webhook_grupo_e_resposta_do_gestor_pelo_whatsapp(client, admin, gestor):
    loja_id, item_id, nome, _ = _loja_do_daniel()
    client.put("/api/whatsapp/meu-numero", json={"telefone": "(82) 99999-1234"}, headers=gestor)
    msg = {"isGroup": True, "phone": "120363000000000001-group", "chatName": "Locus | Loja Teste", "participantPhone": "5582988887777",
           "senderName": "Seu Zé", "fromMe": False, "text": {"message": f"pode pausar o {nome}"}}
    assert client.post("/api/whatsapp/webhook", json=msg).json()["ignorada"] == "grupo sem loja vinculada"
    g = next(x for x in client.get("/api/whatsapp/grupos", headers=admin).json() if x["grupo_id"] == msg["phone"])
    assert g["nome"] == "Locus | Loja Teste"
    client.patch(f"/api/whatsapp/grupos/{g['id']}", json={"loja_id": loja_id}, headers=admin)
    sid = client.post("/api/whatsapp/webhook", json=msg).json()["solicitacao"]
    pedido = next(x for x in client.get("/api/pedidos", headers=gestor).json()["itens"] if x["id"] == sid)
    assert any(f"SIM {sid}" in m["texto"] for m in pedido["mensagens"])  # gestor avisado

    resp = {"isGroup": False, "phone": "5582999991234", "fromMe": False, "text": {"message": f"sim {sid}"}}
    assert client.post("/api/whatsapp/webhook", json=resp).json()["estado"] == "aplicada"
    assert SessionLocal().get(Item, item_id).status == "UNAVAILABLE"
    # conversa normal no grupo nao vira pedido
    msg["text"]["message"] = "bom dia, hoje abrimos mais cedo"
    assert client.post("/api/whatsapp/webhook", json=msg).json()["solicitacao"] is None
