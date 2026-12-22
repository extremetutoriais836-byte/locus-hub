from sqlalchemy import select

from app.db import SessionLocal
from app.ifood.client import MockCatalogo
from app.models import Item, Loja, MockCatalogoRemoto, Usuario


def _item_com_complementos(email_gestor):
    db = SessionLocal()
    g = db.scalar(select(Usuario).where(Usuario.email == email_gestor))
    for loja in db.scalars(select(Loja).where(Loja.gestor_id == g.id, Loja.status_conexao == "conectada")):
        for it in db.scalars(select(Item).where(Item.loja_id == loja.id)):
            if it.raw.get("optionGroups") and it.raw["item"].get("contextModifiers"):
                return it.id, loja.merchant_id, it.ifood_id
    raise AssertionError("seed sem item com complementos")


def test_login_e_papeis(client, admin, gestor, leitura):
    assert client.get("/api/panorama", headers=admin).status_code == 200
    assert client.get("/api/panorama", headers=gestor).status_code == 403
    assert client.get("/api/panorama").status_code == 401
    assert client.post("/api/auth/login", json={"email": "isaac@locus.local", "senha": "errada"}).status_code == 401


def test_isolamento_de_carteira(client, admin, gestor, outro_gestor, leitura):
    todas = client.get("/api/lojas", headers=admin).json()
    minhas = client.get("/api/lojas", headers=gestor).json()
    da_leitura = client.get("/api/lojas", headers=leitura).json()
    assert len(todas) == 160
    assert 0 < len(minhas) < 160
    assert {l["id"] for l in da_leitura} == {l["id"] for l in minhas}
    alheia = next(l for l in todas if l["id"] not in {m["id"] for m in minhas})
    assert client.get(f"/api/lojas/{alheia['id']}", headers=gestor).status_code == 404
    assert client.get(f"/api/lojas/{alheia['id']}/cardapio", headers=gestor).status_code == 404
    mapa = client.get("/api/mapa-calor", headers=gestor).json()
    assert sum(e["lojas"] for e in mapa["estados"]) == len(minhas)
    mapa_admin = client.get("/api/mapa-calor", headers=admin).json()
    por_uf = {e["uf"]: e["lojas"] for e in mapa_admin["estados"]}
    assert por_uf == {"AL": 132, "SC": 28}
    assert max(e["intensidade"] for e in mapa["estados"]) == 1.0
    fila = client.get("/api/fila", headers=outro_gestor).json()["itens"]
    assert all(f["loja_id"] not in {m["id"] for m in minhas} for f in fila)


def test_leitura_nao_edita(client, leitura):
    item_id, _, _ = _item_com_complementos("daniel@locus.local")
    assert client.patch(f"/api/itens/{item_id}", json={"nome": "x"}, headers=leitura).status_code == 403


def test_editar_nome_nao_apaga_complementos_no_ifood(client, gestor):
    item_id, merchant, ifood_id = _item_com_complementos("daniel@locus.local")
    db = SessionLocal()
    antes = db.scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == ifood_id)).payload
    r = client.patch(f"/api/itens/{item_id}", json={"nome": "Nome novo", "descricao": "Descricao nova"}, headers=gestor)
    assert r.status_code == 200, r.text
    db = SessionLocal()
    depois = db.scalar(select(MockCatalogoRemoto).where(MockCatalogoRemoto.ifood_id == ifood_id)).payload
    assert depois["optionGroups"] == antes["optionGroups"] and depois["optionGroups"]
    assert depois["options"] == antes["options"]
    assert depois["item"]["contextModifiers"] == antes["item"]["contextModifiers"]
    principal = next(p for p in depois["products"] if p["id"] == depois["item"]["productId"])
    assert principal["name"] == "Nome novo"


def test_falha_no_ifood_devolve_rollback(client, gestor):
    item_id, _, _ = _item_com_complementos("daniel@locus.local")
    preco_antes = SessionLocal().get(Item, item_id).preco
    MockCatalogo.falhar_proxima = True
    r = client.patch(f"/api/itens/{item_id}", json={"preco": 99.9}, headers=gestor)
    assert r.status_code == 502
    assert r.json()["detail"]["rollback"]["preco"] == preco_antes
    assert SessionLocal().get(Item, item_id).preco == preco_antes
    mut = client.get(f"/api/lojas/{SessionLocal().get(Item, item_id).loja_id}/mutacoes", headers=gestor).json()[0]
    assert mut["estado"] == "falhou"


def test_status_e_preco_em_lote(client, gestor, admin):
    lojas = client.get("/api/lojas", headers=gestor).json()
    loja = next(l for l in lojas if l["status_conexao"] == "conectada")
    cat = client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()
    ids = [i["id"] for c in cat["categorias"] for i in c["itens"]][:5]
    r = client.patch("/api/itens/lote/status", json={"item_ids": ids, "status": "UNAVAILABLE"}, headers=gestor)
    assert r.status_code == 200 and not r.json()["falhas"]
    cat2 = client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()
    st = {i["id"]: i["status"] for c in cat2["categorias"] for i in c["itens"]}
    assert all(st[i] == "UNAVAILABLE" for i in ids)
    r = client.patch("/api/itens/lote/preco", json={"itens": [{"item_id": i, "preco": 10.5} for i in ids]}, headers=gestor)
    assert r.status_code == 200 and r.json()["falhas"] == []
    # item de outra carteira no lote -> 404, nada aplicado
    todas = client.get("/api/lojas", headers=admin).json()
    alheia = next(l for l in todas if l["gestor_id"] != loja["gestor_id"] and l["status_conexao"] == "conectada")
    cat3 = client.get(f"/api/lojas/{alheia['id']}/cardapio", headers=admin).json()
    alheio = cat3["categorias"][0]["itens"][0]["id"]
    r = client.patch("/api/itens/lote/status", json={"item_ids": [ids[0], alheio], "status": "AVAILABLE"}, headers=gestor)
    assert r.status_code == 404


def test_sync_atribui_autoria_e_externo(client, admin, gestor):
    lojas = client.get("/api/lojas", headers=gestor).json()
    loja = next(l for l in lojas if l["status_conexao"] == "conectada")
    cat = client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()
    item = cat["categorias"][0]["itens"][0]
    assert client.patch(f"/api/itens/{item['id']}", json={"preco": 77.7}, headers=gestor).status_code == 200
    r = client.post(f"/api/lojas/{loja['id']}/sync", headers=gestor)
    assert r.status_code == 200
    avisos = client.get(f"/api/avisos?loja_id={loja['id']}", headers=gestor).json()["itens"]
    meu = next(a for a in avisos if "77,70" in a["detalhe"])
    assert meu["origem"] == "LOCUS" and meu["autor"] == "Daniel Souza"
    # cron em lote: segredo obrigatorio e mudancas do portal viram EXTERNO
    assert client.post("/api/cron/sync").status_code == 401
    r = client.post("/api/cron/sync?lote=200", headers={"Authorization": "Bearer segredo-de-teste"})
    assert r.status_code == 200 and r.json()["lojas"] > 0
    ext = client.get("/api/avisos?origem=EXTERNO", headers=admin).json()
    assert ext["itens"]


def test_avisos_marcar_lido(client, gestor):
    dados = client.get("/api/avisos?so_nao_lidos=true", headers=gestor).json()
    assert dados["itens"]
    alvo = dados["itens"][0]["id"]
    assert client.post(f"/api/avisos/{alvo}/lido", headers=gestor).status_code == 200
    depois = client.get("/api/avisos?so_nao_lidos=true", headers=gestor).json()
    assert depois["nao_lidos"] == dados["nao_lidos"] - 1


def test_onboarding_gera_codigo_e_mensagem(client, gestor):
    tab = client.get("/api/onboarding", headers=gestor).json()
    pend = next(l for l in tab["lojas"] if l["status_conexao"] != "conectada")
    r = client.post(f"/api/onboarding/{pend['id']}/codigo", headers=gestor)
    assert r.status_code == 200
    j = r.json()
    assert j["codigo"].startswith("LOC-") and j["codigo"] in j["mensagem"]


def test_paineis(client, admin, gestor):
    p = client.get("/api/panorama", headers=admin).json()
    assert p["total_lojas"] == 160 and len(p["por_gestor"]) == 7 and p["serie"]
    d = client.get("/api/dashboard", headers=gestor).json()
    assert d["total_lojas"] < 160
    f = client.get("/api/fila", headers=admin).json()
    niveis = [x["nivel"] for x in f["itens"]]
    ordem = {"critico": 0, "atencao": 1, "ok": 2}
    assert niveis == sorted(niveis, key=ordem.get)
    fechadas = [x for x in f["itens"] if x["status_operacao"] == "fechada_expediente"]
    assert fechadas and all("Fechada fora do expediente" not in " ".join(x["motivos"]) or x["nivel"] == "ok" for x in fechadas)


def test_login_ignora_espacos_colados(client):
    r = client.post("/api/auth/login", json={"email": " isaac@locus.local ", "senha": "locus2026 \n"})
    assert r.status_code == 200


def test_mapa_por_loja_respeita_carteira(client, admin, gestor):
    todas = client.get("/api/mapa", headers=admin).json()["lojas"]
    minhas = client.get("/api/mapa", headers=gestor).json()["lojas"]
    assert len(todas) == 160 and 0 < len(minhas) < 160
    for l in todas:
        assert -30 < l["lat"] < -8 and -51 < l["lon"] < -35
        assert l["nivel"] in ("critico", "atencao", "ok")



def test_inicio_fala_a_lingua_do_gestor(client, gestor, admin):
    d = client.get("/api/inicio", headers=gestor).json()
    assert d["itens"] and all(i["nivel"] != "ok" for i in d["itens"])
    for i in d["itens"]:
        assert i["passos"] and all(p["motivo"] and p["fazer"] for p in i["passos"])
        assert "desvio" not in " ".join(i["motivos"]).lower()
    assert d["por_gestor"] == []
    assert client.get("/api/inicio", headers=admin).json()["por_gestor"]


def test_acompanhamento_assumir_anotar_concluir(client, gestor, outro_gestor, leitura):
    loja = client.get("/api/inicio", headers=gestor).json()["itens"][0]["loja_id"]
    assert client.post(f"/api/lojas/{loja}/anotacoes", headers=leitura, json={"tipo": "assumiu"}).status_code == 403
    assert client.post(f"/api/lojas/{loja}/anotacoes", headers=outro_gestor, json={"tipo": "assumiu"}).status_code == 404
    assert client.post(f"/api/lojas/{loja}/anotacoes", headers=gestor, json={"tipo": "nota", "texto": " "}).status_code == 422
    r = client.post(f"/api/lojas/{loja}/anotacoes", headers=gestor, json={"tipo": "assumiu", "texto": "Liguei para o dono"})
    assert r.status_code == 201 and r.json()["em_andamento"]["por"] == "Daniel Souza"
    item = next(i for i in client.get("/api/fila", headers=gestor).json()["itens"] if i["loja_id"] == loja)
    assert item["atendimento"] and item["ultima_nota"]["texto"] == "Liguei para o dono"
    hist = client.get(f"/api/lojas/{loja}/historico", headers=leitura).json()
    assert any(e["classe"] == "equipe" and e["tipo"] == "assumiu" for e in hist)
    r = client.post(f"/api/lojas/{loja}/anotacoes", headers=gestor, json={"tipo": "concluiu", "texto": "Resolvido"})
    assert r.json()["em_andamento"] is None and r.json()["concluido"]["texto"] == "Resolvido"


def test_trocar_a_propria_senha(client, leitura):
    assert client.post("/api/auth/senha", headers=leitura, json={"atual": "errada", "nova": "outrasenha1"}).status_code == 409
    assert client.post("/api/auth/senha", headers=leitura, json={"atual": "locus2026", "nova": "outrasenha1"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "karolaine@locus.local", "senha": "outrasenha1"}).status_code == 200
    assert client.post("/api/auth/senha", headers=leitura, json={"atual": "outrasenha1", "nova": "locus2026"}).status_code == 200


def test_sync_nao_quebra_com_item_que_sumiu_do_ifood(client, gestor):
    from datetime import timedelta

    from sqlalchemy import delete, select

    from app.db import SessionLocal
    from app.models import Item, Loja, MockCatalogoRemoto, agora

    loja = next(l for l in client.get("/api/lojas", headers=gestor).json() if l["status_conexao"] == "conectada")
    cat = client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()
    item = cat["categorias"][0]["itens"][0]
    # alteracao pelo Hub (gera Mutacao ligada ao item) e depois o item some do iFood
    assert client.patch(f"/api/itens/{item['id']}", json={"preco": 31.5}, headers=gestor).status_code == 200
    with SessionLocal() as db:
        it = db.get(Item, item["id"])
        merchant = db.get(Loja, loja["id"]).merchant_id
        db.execute(delete(MockCatalogoRemoto).where(MockCatalogoRemoto.merchant_id == merchant, MockCatalogoRemoto.ifood_id == it.ifood_id))
        db.commit()
    # recem-alterado: o iFood pode estar atrasado, o item continua na tela
    assert client.post(f"/api/lojas/{loja['id']}/sync", headers=gestor).status_code == 200
    nomes = [i["id"] for c in client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()["categorias"] for i in c["itens"]]
    assert item["id"] in nomes
    # depois de um tempo, sai da tela sem apagar o historico (antes dava erro 500)
    with SessionLocal() as db:
        db.get(Item, item["id"]).atualizado_em = agora() - timedelta(hours=1)
        db.commit()
    assert client.post(f"/api/lojas/{loja['id']}/sync", headers=gestor).status_code == 200
    nomes = [i["id"] for c in client.get(f"/api/lojas/{loja['id']}/cardapio", headers=gestor).json()["categorias"] for i in c["itens"]]
    assert item["id"] not in nomes
    with SessionLocal() as db:
        assert db.scalar(select(Item.status).where(Item.id == item["id"])) == "REMOVIDO"
