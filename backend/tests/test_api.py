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


def test_cx_resumo_caixa_e_resposta(client, admin, gestor, leitura, outro_gestor):
    r = client.get("/api/cx?dias=30", headers=admin).json()
    assert not r["vazio"] and r["kpis"]["total"] > 500
    assert sum(d["total"] for d in r["distribuicao"]) == r["kpis"]["total"]
    assert r["motivos_negativos"] and r["lojas"]
    assert r["lojas"][0]["nota"] <= r["lojas"][-1]["nota"]

    caixa = client.get("/api/cx/avaliacoes?situacao=sem_resposta&nota=negativas", headers=gestor).json()
    assert caixa["total"] > 0
    av = caixa["itens"][0]
    assert av["nota"] <= 3 and av["sugestao"] and av["resposta"] == ""
    minhas = {l["id"] for l in client.get("/api/lojas", headers=gestor).json()}
    assert all(i["loja_id"] in minhas for i in caixa["itens"])

    url = f"/api/cx/avaliacoes/{av['id']}/resposta"
    assert client.post(url, json={"texto": "Obrigado!"}, headers=leitura).status_code == 403
    assert client.post(url, json={"texto": "Obrigado!"}, headers=outro_gestor).status_code == 404
    ok = client.post(url, json={"texto": "Oi! Pedimos desculpas."}, headers=gestor)
    assert ok.status_code == 200 and ok.json()["respondida_por"] == "Daniel Souza"
    assert client.post(url, json={"texto": "de novo"}, headers=gestor).status_code == 409

    por_motivo = client.get("/api/cx/avaliacoes?motivo=atraso", headers=admin).json()
    assert all(any(m["chave"] == "atraso" for m in i["motivos"]) for i in por_motivo["itens"])
    assert client.post("/api/cx/demo", headers=admin).status_code == 409
    assert client.post("/api/cx/demo", headers=gestor).status_code == 403
