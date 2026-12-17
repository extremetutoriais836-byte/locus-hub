from sqlalchemy import select

from app.campanhas.entender import LojaRef, entender
from app.db import SessionLocal
from app.ifood.client import ESTOQUE_MOCK
from app.models import Aviso, Item, Loja, MockCatalogoRemoto, Usuario
from app.whatsapp.interpretar import ItemRef

LOJAS = [LojaRef(1, "Açaí da Dai Pajuçara"), LojaRef(2, "Acai Centro"), LojaRef(3, "Point do Acai Centro"), LojaRef(4, "Barraca Orla"), LojaRef(5, "Smash Prime")]
ACAI = [ItemRef(11, "Acai 300ml", 16.9, "AVAILABLE"), ItemRef(12, "Acai 500ml", 22.9, "AVAILABLE"), ItemRef(13, "Refrigerante lata", 6, "AVAILABLE")]
BARRACA = [ItemRef(41, "Isca de peixe", 59.9, "AVAILABLE"), ItemRef(42, "Camarao alho e oleo", 79.9, "AVAILABLE"), ItemRef(43, "Agua de coco", 8, "AVAILABLE")]
SMASH = [ItemRef(51, "Smash classico", 24.9, "AVAILABLE"), ItemRef(52, "Fritas", 14.9, "AVAILABLE"), ItemRef(53, "Combo smash + fritas + refri", 39.9, "AVAILABLE")]
CARD = {1: ACAI, 2: ACAI, 3: ACAI, 4: BARRACA, 5: SMASH}


def _e(texto, fixa=None):
    p = entender(texto, LOJAS, lambda i: CARD[i], fixa)
    return p.tipo, [(a["loja_id"], a["item_id"], a["limite"]) for a in p.acoes]


def test_entende_pedidos_em_linguagem_livre():
    assert _e("na Açaí da Dai Pajuçara, pausa o açaí 300ml quando vender 50") == ("limite", [(1, 11, 50)])
    assert _e("campanha isca: Smash Prime, smash clássico 30 e fritas 20") == ("limite", [(5, 51, 30), (5, 52, 20)])
    assert _e("quando sair 40 açaí 500ml nas lojas Acai Centro e Point do Acai Centro, pausa") == ("limite", [(2, 12, 40), (3, 12, 40)])
    assert _e("limita o smash classico a 25 vendas na Smash Prime") == ("limite", [(5, 51, 25)])
    assert _e("Barraca Orla: isca de peixe limite 15, camarão alho e óleo 10") == ("limite", [(4, 41, 15), (4, 42, 10)])
    assert _e("na barraca orla deixa a agua de coco e a isca de peixe com 30 unidades cada") == ("limite", [(4, 43, 30), (4, 41, 30)])
    assert _e("Acai Centro açaí 300ml e 500ml até 50") == ("limite", [(2, 11, 50), (2, 12, 50)])
    assert _e("pausa o açaí 300ml quando vender 50", LojaRef(2, "Acai Centro")) == ("limite", [(2, 11, 50)])  # loja do grupo
    assert _e("encerra a campanha 3")[0] == "encerrar"
    assert _e("como está a campanha?")[0] == "consulta"
    assert _e("bom dia pessoal")[0] is None
    assert _e("pausa o açaí 300ml")[0] is None  # pausa simples nao e campanha


def test_pede_esclarecimento_quando_falta_algo():
    p = entender("pausa o açaí 300ml quando vender 50", LOJAS, lambda i: CARD[i])
    assert not p.acoes and "qual loja" in p.duvida
    p = entender("na Acai Centro pausa o acai 700ml depois de 10 vendas", LOJAS, lambda i: CARD[i])
    assert not p.acoes and "acai 700ml" in p.duvida


def _cenario():
    db = SessionLocal()
    g = db.scalar(select(Usuario).where(Usuario.email == "daniel@locus.local"))
    loja = db.scalars(select(Loja).where(Loja.gestor_id == g.id, Loja.status_conexao == "conectada")).all()[-1]
    itens = db.scalars(select(Item).where(Item.loja_id == loja.id, Item.status == "AVAILABLE").order_by(Item.id)).all()
    return loja, itens


def test_gestor_pede_e_isca_pausa_sozinha_ao_atingir_o_limite(client, gestor, leitura, outro_gestor):
    loja, itens = _cenario()
    isca = itens[0]
    texto = f"na {loja.nome}, pausa o {isca.nome} quando vender 3"
    assert client.post("/api/campanhas/pedir", json={"texto": texto}, headers=leitura).status_code == 403
    r = client.post("/api/campanhas/pedir", json={"texto": texto}, headers=outro_gestor).json()
    assert not r["ok"] and "qual loja" in r["resposta"]  # loja de outra carteira nao existe para ele

    r = client.post("/api/campanhas/pedir", json={"texto": texto}, headers=gestor)
    assert r.status_code == 200 and r.json()["ok"], r.text
    cid = r.json()["campanha"]
    db = SessionLocal()
    remoto = db.scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == isca.ifood_id)).payload
    assert remoto[ESTOQUE_MOCK] == 3  # o limite virou estoque no iFood

    camp = next(c for c in client.get("/api/campanhas", headers=gestor).json()["itens"] if c["id"] == cid)
    ci = camp["itens"][0]
    assert ci["item_id"] == isca.id and ci["limite"] == 3 and ci["estado"] == "vendendo"

    r = client.post(f"/api/campanhas/itens/{ci['id']}/simular-venda", json={"quantidade": 2}, headers=gestor).json()
    assert r["itens"][0]["restante"] == 1 and r["itens"][0]["vendidas"] == 2
    assert SessionLocal().get(Item, isca.id).status == "AVAILABLE"
    r = client.post(f"/api/campanhas/itens/{ci['id']}/simular-venda", json={"quantidade": 1}, headers=gestor).json()
    assert r["itens"][0]["estado"] == "esgotado" and r["estado"] == "encerrada"
    db = SessionLocal()
    assert db.get(Item, isca.id).status == "UNAVAILABLE"
    remoto = db.scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == isca.ifood_id)).payload
    assert remoto["item"]["status"] == "UNAVAILABLE" and ESTOQUE_MOCK not in remoto  # pausado e sem trava de estoque
    assert db.scalar(select(Aviso).where(Aviso.loja_id == loja.id, Aviso.tipo == "isca"))
    assert "_estoque_mock" not in str(db.get(Item, isca.id).raw)


def test_encerrar_tira_o_limite_e_reativa(client, gestor):
    loja, itens = _cenario()
    a, b = itens[1], itens[2]
    r = client.post("/api/campanhas/pedir", json={"texto": f"{loja.nome}: {a.nome} limite 5, {b.nome} 8"}, headers=gestor).json()
    assert r["ok"], r
    cid = r["campanha"]
    r = client.post("/api/campanhas/pedir", json={"texto": f"como está a campanha {cid}?"}, headers=gestor).json()
    assert "0 de 5" in r["resposta"] and "0 de 8" in r["resposta"]
    r = client.post("/api/campanhas/pedir", json={"texto": f"encerra a campanha {cid}"}, headers=gestor).json()
    assert r["ok"] and r["entendido"] == "encerrar"
    db = SessionLocal()
    remoto = db.scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == a.ifood_id)).payload
    assert ESTOQUE_MOCK not in remoto
    assert client.get("/api/campanhas?estado=encerrada", headers=gestor).json()["itens"][0]["id"] == cid


def test_gestor_pede_pelo_whatsapp_e_lojista_passa_por_aprovacao(client, admin, gestor):
    loja, itens = _cenario()
    isca = itens[3]
    client.put("/api/whatsapp/meu-numero", json={"telefone": "(82) 99999-1234"}, headers=gestor)
    msg = {"isGroup": False, "phone": "5582999991234", "fromMe": False, "text": {"message": f"na {loja.nome} pausa o {isca.nome} quando vender 20"}}
    r = client.post("/api/whatsapp/webhook", json=msg).json()
    assert r["agente"] == "limite" and r["campanha"]

    # Lojista pedindo no grupo: vira pedido de aprovacao, nao pausa na hora.
    gid = "120363000000000099-group"
    base = {"isGroup": True, "phone": gid, "chatName": "Locus | Isca", "participantPhone": "5582900000001", "senderName": "Dona Ana", "fromMe": False}
    client.post("/api/whatsapp/webhook", json={**base, "text": {"message": "oi"}})
    g = next(x for x in client.get("/api/whatsapp/grupos", headers=admin).json() if x["grupo_id"] == gid)
    client.patch(f"/api/whatsapp/grupos/{g['id']}", json={"loja_id": loja.id}, headers=admin)
    outro = itens[4]
    sid = client.post("/api/whatsapp/webhook", json={**base, "text": {"message": f"pausa o {outro.nome} quando vender 10"}}).json()["solicitacao"]
    pedido = next(x for x in client.get("/api/pedidos", headers=gestor).json()["itens"] if x["id"] == sid)
    assert pedido["acoes"][0]["tipo"] == "limite" and pedido["acoes"][0]["depois"] == 10
    assert SessionLocal().get(Item, outro.id).status == "AVAILABLE"
    assert client.post(f"/api/pedidos/{sid}/aprovar", headers=gestor).json()["estado"] == "aplicada"
    ativas = client.get("/api/campanhas", headers=gestor).json()["itens"]
    assert any(ci["item_id"] == outro.id and ci["limite"] == 10 for c in ativas for ci in c["itens"])

    # Gestor no grupo: executa direto, sem aprovacao.
    base["participantPhone"] = "5582999991234"
    r = client.post("/api/whatsapp/webhook", json={**base, "text": {"message": f"{itens[5].nome} limite 7"}}).json()
    assert r["agente"] == "limite" and r["campanha"]
