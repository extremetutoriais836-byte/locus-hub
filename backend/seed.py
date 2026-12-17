"""Popula o banco com dados ficticios para desenvolvimento e demonstracao.

    python seed.py            # recria tudo (APAGA o banco configurado em DATABASE_URL)

Gera: 1 admin, 7 gestores, 1 usuario de leitura, 160 lojas (AL 132, SC 28),
12 meses de metricas diarias por loja, cardapio com complementos e precos por canal,
avisos historicos e algumas mudancas "feitas no Portal do Parceiro" pendentes de
sincronizacao, para a central de avisos mostrar origem EXTERNO na primeira rodada.

Senha padrao dos usuarios do seed: locus2026 (ou SEED_SENHA). Em ENV=prod o seed
exige SEED_SENHA e SEED_CONFIRMAR=1.
"""
from __future__ import annotations

import copy
import math
import os
import random
import sys
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import insert

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.ifood.payload import extrair_resumo
from app.models import (
    Aviso, AvisoLido, Categoria, Item, Loja, MetricaDiaria, MockCatalogoRemoto, Snapshot, Usuario,
)
from app.security import hash_senha

R = random.Random(2026)
DOMINIO = "locus.local"

GESTORES = ["Daniel Souza", "Bruna Lima", "Caio Ferreira", "Fernanda Rocha", "Gustavo Alves", "Helena Costa", "Igor Martins"]

CIDADES = {
    "AL": ["Maceio", "Maceio", "Maceio", "Arapiraca", "Marechal Deodoro", "Maragogi", "Sao Miguel dos Milagres", "Penedo", "Rio Largo"],
    "SC": ["Florianopolis", "Balneario Camboriu", "Joinville", "Itajai", "Blumenau"],
}

# segmento: (faturamento diario base, volatilidade relativa, ticket medio)
SEGMENTOS = {
    "Acaiteria": (1500, 0.18, 32),
    "Hamburgueria": (2600, 0.14, 48),
    "Pizzaria": (3000, 0.15, 72),
    "Marmitaria": (1700, 0.06, 26),
    "Japonesa": (3400, 0.16, 95),
    "Barraca de praia": (2200, 0.38, 64),
    "Doceria": (900, 0.2, 38),
    "Pastelaria": (1100, 0.12, 30),
}

NOMES = {
    "Acaiteria": ["Acai", "Acai da", "Point do Acai", "Tropical Acai"],
    "Hamburgueria": ["Burger", "Smash", "Brasa Burger", "Hamburgueria"],
    "Pizzaria": ["Pizzaria", "Forno", "La Pizza", "Pizza"],
    "Marmitaria": ["Marmitaria", "Cozinha da", "Sabor de Casa", "Prato Feito"],
    "Japonesa": ["Sushi", "Temaki", "Japa", "Hashi"],
    "Barraca de praia": ["Barraca", "Quiosque", "Beira Mar", "Pe na Areia"],
    "Doceria": ["Doceria", "Doces da", "Brigaderia", "Confeitaria"],
    "Pastelaria": ["Pastel", "Pastelaria", "Pastel do", "Casa do Pastel"],
}
SUFIXOS = ["Pajucara", "Ponta Verde", "Jatiuca", "Centro", "Farol", "Stella Maris", "Cruz das Almas", "Mangabeiras",
           "Gruta", "Serraria", "Benedito Bentes", "Tabuleiro", "Barra", "Litoral", "Praia", "Orla", "Lagoa", "Prime",
           "Express", "Gourmet", "Raiz", "do Bairro", "Real", "Nordeste", "Artesanal", "Premium", "Mar Azul", "Sol"]
PESSOAS = ["Ana", "Joao", "Marcos", "Patricia", "Rafael", "Luciana", "Pedro", "Juliana", "Carlos", "Renata", "Tiago",
           "Camila", "Eduardo", "Aline", "Rodrigo", "Vanessa", "Bruno", "Leticia", "Felipe", "Mariana"]

CARDAPIOS = {
    "Acaiteria": {"Copos": [("Acai 300ml", 16.9), ("Acai 500ml", 22.9), ("Acai 700ml", 29.9), ("Acai 1L", 39.9)],
                  "Combos": [("Combo casal 2x500ml", 42.9), ("Combo familia 1,5L", 59.9)], "Bebidas": [("Agua 500ml", 3.5), ("Refrigerante lata", 6.0)]},
    "Hamburgueria": {"Burgers": [("Smash classico", 24.9), ("Duplo bacon", 34.9), ("Cheddar melt", 31.9), ("Frango crispy", 27.9)],
                     "Combos": [("Combo smash + fritas + refri", 39.9), ("Combo duplo", 49.9)], "Acompanhamentos": [("Fritas", 14.9), ("Onion rings", 17.9)], "Bebidas": [("Refrigerante lata", 6.5)]},
    "Pizzaria": {"Pizzas": [("Calabresa", 49.9), ("Margherita", 47.9), ("Frango com catupiry", 54.9), ("Portuguesa", 54.9), ("Quatro queijos", 57.9)],
                 "Doces": [("Chocolate com morango", 52.9)], "Bebidas": [("Refrigerante 2L", 14.0), ("Suco 1L", 12.0)]},
    "Marmitaria": {"Marmitas": [("Marmita de frango", 19.9), ("Marmita de carne", 23.9), ("Marmita fitness", 24.9), ("Feijoada", 27.9)],
                   "Extras": [("Ovo frito", 3.0), ("Salada", 6.0)], "Bebidas": [("Suco natural", 7.0)]},
    "Japonesa": {"Combinados": [("Combinado 20 pecas", 69.9), ("Combinado 40 pecas", 119.9)], "Temakis": [("Temaki salmao", 29.9), ("Temaki skin", 24.9)],
                 "Quentes": [("Hot roll 10un", 27.9), ("Yakisoba", 34.9)], "Bebidas": [("Cha gelado", 7.0)]},
    "Barraca de praia": {"Petiscos": [("Isca de peixe", 59.9), ("Camarao alho e oleo", 79.9), ("Macaxeira frita", 29.9)],
                         "Pratos": [("Peixe frito com pirao", 119.9), ("Moqueca", 139.9)], "Bebidas": [("Agua de coco", 8.0), ("Cerveja long neck", 12.0)]},
    "Doceria": {"Bolos": [("Fatia de bolo de pote", 14.9), ("Bolo no pote ninho", 16.9)], "Docinhos": [("Caixa 6 brigadeiros", 21.9), ("Caixa 12 brigadeiros", 39.9)],
                "Tortas": [("Torta de limao", 18.9)]},
    "Pastelaria": {"Pasteis": [("Pastel de carne", 9.9), ("Pastel de queijo", 9.9), ("Pastel de frango", 10.9), ("Pastel especial", 14.9)],
                   "Bebidas": [("Caldo de cana 500ml", 8.0), ("Refrigerante lata", 6.0)]},
}
COMPLEMENTOS = {
    "Acaiteria": [("Adicionais", 0, 5, [("Leite ninho", 3.0), ("Pacoca", 2.0), ("Granola", 2.0), ("Nutella", 6.0)]),
                  ("Fruta", 0, 2, [("Banana", 0.0), ("Morango", 3.0)])],
    "Hamburgueria": [("Ponto da carne", 1, 1, [("Ao ponto", 0.0), ("Bem passado", 0.0)]), ("Adicionais", 0, 3, [("Bacon", 5.0), ("Cheddar extra", 4.0)])],
    "Pizzaria": [("Borda", 0, 1, [("Catupiry", 9.0), ("Cheddar", 9.0)])],
    "Marmitaria": [("Acompanhamento", 1, 2, [("Arroz", 0.0), ("Feijao", 0.0), ("Macarrao", 0.0)])],
    "Japonesa": [("Molho", 0, 2, [("Shoyu", 0.0), ("Tare", 1.5)])],
    "Barraca de praia": [("Acompanhamento", 0, 2, [("Vinagrete", 0.0), ("Farofa", 4.0)])],
    "Doceria": [("Embalagem", 0, 1, [("Para presente", 5.0)])],
    "Pastelaria": [("Molho", 0, 2, [("Vinagrete", 0.0), ("Pimenta", 0.0)]), ("Cebola", 1, 1, [("Com cebola", 0.0), ("Sem cebola", 0.0)])],
}


def _uid(prefixo: str, *partes) -> str:
    return f"{prefixo}-" + "-".join(str(p) for p in partes)


def montar_raw(loja_n: int, cat_id: str, cat_nome: str, idx: int, nome: str, preco: float, segmento: str) -> dict:
    """Item no formato do catalogo v2 do iFood, com complementos e preco por canal."""
    item_id = _uid("it", loja_n, idx)
    prod_id = _uid("pr", loja_n, idx)
    grupos, opcoes, produtos = [], [], [{"id": prod_id, "name": nome, "description": f"{nome} preparado na hora.", "externalCode": f"EXT{loja_n:03d}{idx:03d}"}]
    if not cat_nome.startswith("Bebidas") and R.random() < 0.85:
        for gi, (gnome, gmin, gmax, ops) in enumerate(COMPLEMENTOS[segmento]):
            gid = _uid("og", loja_n, idx, gi)
            ids = []
            for oi, (onome, opreco) in enumerate(ops):
                oid, opid = _uid("op", loja_n, idx, gi, oi), _uid("pr", loja_n, idx, gi, oi)
                ids.append(oid)
                produtos.append({"id": opid, "name": onome})
                op = {"id": oid, "productId": opid, "status": "AVAILABLE", "price": {"value": opreco, "originalValue": None}}
                if opreco:
                    op["contextModifiers"] = [{"catalogContext": "WHITELABEL", "price": {"value": round(opreco * 0.95, 2)}, "status": "AVAILABLE"}]
                opcoes.append(op)
            grupos.append({"id": gid, "name": gnome, "min": gmin, "max": gmax, "status": "AVAILABLE", "optionIds": ids})
        produtos[0]["optionGroups"] = [{"id": g["id"], "min": g["min"], "max": g["max"]} for g in grupos]
    item = {
        "id": item_id, "productId": prod_id, "categoryId": cat_id, "status": "AVAILABLE", "index": idx,
        "price": {"value": preco, "originalValue": None}, "externalCode": f"EXT{loja_n:03d}{idx:03d}",
    }
    if R.random() < 0.6:
        item["contextModifiers"] = [
            {"catalogContext": "WHITELABEL", "price": {"value": round(preco * 0.92, 2)}, "status": "AVAILABLE"},
            {"catalogContext": "INDOOR", "price": {"value": round(preco * 0.9, 2)}, "status": "AVAILABLE"},
        ]
    return {"item": item, "category": {"id": cat_id, "name": cat_nome}, "products": produtos, "optionGroups": grupos, "options": opcoes}


def cenarios(n_lojas: int) -> dict:
    """Cenarios do semaforo por posicao da loja. Deterministico (RNG proprio), para que
    as etapas da carga em producao gerem o mesmo resultado em requisicoes separadas."""
    r = random.Random(7)
    idx = list(range(n_lojas))
    r.shuffle(idx)
    cen = {}
    for i in idx[:4]:
        cen[i] = ("op", "penalidade", "Suspensa por atraso recorrente")
    for i in idx[4:6]:
        cen[i] = ("op", "repasse_bloqueado", "Pendencia de documentacao")
    for i in idx[6:10]:
        cen[i] = ("op", "pdv_desconectado", "Sem polling ha mais de 30 min")
    for i in idx[10:28]:
        cen[i] = ("queda", r.uniform(0.2, 0.35))
    for i in idx[28:40]:
        cen[i] = ("op", "pausa", r.choice(["Pausa de 30 min pelo lojista", "Falta de entregador", "Pausa por alto volume"]))
    for i in idx[40:70]:
        cen[i] = ("queda", r.uniform(0.1, 0.14))
    for i in idx[70:80]:
        cen[i] = ("cancel", r.uniform(0.06, 0.08))
    for i in idx[80:88]:
        cen[i] = ("nota", r.uniform(3.6, 4.1))
    for i in idx[88:125]:
        cen[i] = ("op", "fechada_expediente", "Fora do horario de funcionamento")
    return cen


SAZONAL = [0.85, 0.8, 0.88, 0.95, 1.15, 1.3, 1.2]  # seg..dom


def gerar_metricas(loja_id: int, pos: int, seg: str, c, ref: date) -> list[dict]:
    """365 dias de metricas de uma loja, com RNG proprio da loja (deterministico)."""
    r = random.Random(10_000 + pos)
    base, vol, ticket = SEGMENTOS[seg]
    base *= r.uniform(0.5, 1.8)
    ticket *= r.uniform(0.85, 1.15)
    tendencia = r.uniform(-0.15, 0.35)
    linhas = []
    for d in range(365):
        dia = ref - timedelta(days=364 - d)
        fator = SAZONAL[dia.weekday()] * (1 + tendencia * d / 365)
        if seg == "Barraca de praia":
            fator *= 1 + 0.35 * math.cos((dia.timetuple().tm_yday - 15) / 365 * 2 * math.pi)
        ultimos7 = (ref - dia).days < 7
        # semanas historicas variam pouco entre si; ruido diario se compensa
        fat = max(0.0, base * fator * r.gauss(1, vol / 2.6))
        nota_media = r.uniform(4.5, 4.9)
        taxa_cancel = r.uniform(0.01, 0.03)
        if ultimos7 and c:
            if c[0] == "queda":
                fat *= 1 - c[1]
            elif c[0] == "cancel":
                taxa_cancel = c[1]
            elif c[0] == "nota":
                nota_media = c[1]
            elif c[0] == "op" and c[1] in ("penalidade", "repasse_bloqueado") and (ref - dia).days < 2:
                fat = 0.0
        pedidos = int(round(fat / ticket))
        fat = round(pedidos * ticket * r.uniform(0.97, 1.03), 2) if pedidos else 0.0
        cancel = r.binomialvariate(pedidos, taxa_cancel) if pedidos else 0
        n_av = r.binomialvariate(pedidos, 0.12) if pedidos else 0
        soma = min(5 * n_av, max(n_av, n_av * nota_media + r.gauss(0, 0.5 * math.sqrt(n_av)))) if n_av else 0.0
        linhas.append({
            "loja_id": loja_id, "data": dia, "faturamento": fat, "pedidos": pedidos, "cancelados": cancel,
            "avaliacoes": n_av, "avaliacao_soma": round(soma, 2),
        })
    return linhas


def popular_metricas(db, lojas: list) -> int:
    """Gera e grava as metricas das lojas dadas (apaga as que ja existirem para elas)."""
    from sqlalchemy import delete, func, select

    ref = date.today() - timedelta(days=1)  # BI do iFood: dados ate o dia anterior
    todas = list(db.scalars(select(Loja.id).order_by(Loja.id)))
    pos = {lid: i for i, lid in enumerate(todas)}
    cen = cenarios(len(todas))
    ids = [l.id for l in lojas]
    db.execute(delete(MetricaDiaria).where(MetricaDiaria.loja_id.in_(ids)))
    linhas = []
    for l in lojas:
        linhas.extend(gerar_metricas(l.id, pos[l.id], l.segmento, cen.get(pos[l.id]), ref))
    for k in range(0, len(linhas), 5000):
        db.execute(insert(MetricaDiaria), linhas[k:k + 5000])
    return len(linhas)


def main():
    if settings.is_prod and not (os.getenv("SEED_SENHA") and os.getenv("SEED_CONFIRMAR") == "1"):
        sys.exit("Em ENV=prod defina SEED_SENHA e SEED_CONFIRMAR=1 (o seed APAGA o banco).")
    print(popular(recriar=True))


def popular(recriar: bool, com_metricas: bool = True) -> str:
    senha = os.getenv("SEED_SENHA", "locus2026")
    if recriar:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    db = SessionLocal()
    hoje = date.today()
    ref = hoje - timedelta(days=1)  # BI do iFood: dados ate o dia anterior
    agora = datetime.now(timezone.utc).replace(tzinfo=None)

    h = hash_senha(senha)
    admin = Usuario(email=f"isaac@{DOMINIO}", nome="Isaac", senha_hash=h, papel="admin")
    db.add(admin)
    gestores = []
    for nome in GESTORES:
        g = Usuario(email=f"{nome.split()[0].lower()}@{DOMINIO}", nome=nome, senha_hash=h, papel="gestor")
        db.add(g)
        gestores.append(g)
    db.flush()
    leitura = Usuario(email=f"karolaine@{DOMINIO}", nome="Karolaine", senha_hash=h, papel="leitura", carteira_de_id=gestores[0].id)
    db.add(leitura)
    db.flush()

    # --- lojas ---
    ufs = ["AL"] * 132 + ["SC"] * 28
    usados = set()
    lojas: list[tuple[Loja, str, dict]] = []
    for n, uf in enumerate(ufs, start=1):
        seg = R.choice(list(SEGMENTOS))
        while True:
            nome = f"{R.choice(NOMES[seg])} {R.choice(SUFIXOS)}"
            if nome not in usados:
                usados.add(nome)
                break
        gestor = gestores[(n - 1) % len(gestores)] if uf == "AL" else gestores[5 + (n % 2)]
        r = R.random()
        conexao = "conectada" if r < 0.7 else ("convidada" if r < 0.88 else "pendente")
        pessoa = R.choice(PESSOAS)
        loja = Loja(
            nome=nome, merchant_id=f"mock-{n:04d}-{R.getrandbits(32):08x}", cnpj=f"{R.randint(10**13, 10**14 - 1)}",
            segmento=seg, cidade=R.choice(CIDADES[uf]), uf=uf, gestor_id=gestor.id,
            responsavel_nome=f"{pessoa} {R.choice(['Silva', 'Santos', 'Oliveira', 'Souza', 'Lima'])}",
            responsavel_whatsapp=f"+55 {82 if uf == 'AL' else 48} 9{R.randint(1000, 9999)}-{R.randint(1000, 9999)}",
            status_conexao=conexao, conectada_em=agora - timedelta(days=R.randint(5, 200)) if conexao == "conectada" else None,
            horario_abre=R.choice(["10:00", "11:00", "17:00", "18:00"]), horario_fecha=R.choice(["22:00", "23:00", "23:59"]),
        )
        if conexao == "convidada":
            loja.codigo_vinculo = "LOC-" + "".join(R.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
            loja.codigo_gerado_em = agora - timedelta(days=R.randint(1, 20))
        db.add(loja)
        lojas.append((loja, seg, {}))
    db.flush()

    # --- status de operacao dos cenarios (metricas sao geradas em outra etapa) ---
    cen = cenarios(len(lojas))
    for i, (loja, _, _) in enumerate(lojas):
        c = cen.get(i)
        if c and c[0] == "op":
            loja.status_operacao, loja.status_detalhe = c[1], c[2]
    if com_metricas:
        db.flush()
        popular_metricas(db, [l for l, _, _ in lojas])

    # --- cardapio (lado iFood simulado + copia local + snapshot) ---
    total_itens = 0
    for n, (loja, seg, _) in enumerate(lojas, start=1):
        if loja.status_conexao != "conectada":
            continue
        snap = {}
        ix = 0
        for ci, (cat_nome, itens) in enumerate(CARDAPIOS[seg].items()):
            cat_id = _uid("cat", n, ci)
            cat = Categoria(loja_id=loja.id, ifood_id=cat_id, nome=cat_nome, ordem=ci)
            db.add(cat)
            for nome, preco in itens:
                preco = round(preco * R.uniform(0.9, 1.15), 1) - 0.01
                raw = montar_raw(n, cat_id, cat_nome, ix, nome, round(preco, 2), seg)
                if R.random() < 0.06:
                    raw["item"]["status"] = "UNAVAILABLE"
                ix += 1
                res = extrair_resumo(raw)
                db.add(Item(loja_id=loja.id, categoria=cat, ifood_id=raw["item"]["id"], raw=copy.deepcopy(raw), **res))
                db.add(MockCatalogoRemoto(merchant_id=loja.merchant_id, ifood_id=raw["item"]["id"], payload=copy.deepcopy(raw)))
                snap[raw["item"]["id"]] = res
                total_itens += 1
        db.add(Snapshot(loja_id=loja.id, conteudo=snap, criado_em=agora - timedelta(minutes=40)))
        loja.sincronizada_em = agora - timedelta(minutes=40)
    db.flush()

    # Mudancas "feitas no Portal do Parceiro" ainda nao sincronizadas: viram avisos EXTERNO no primeiro sync.
    conectadas = [l for l, _, _ in lojas if l.status_conexao == "conectada"]
    for loja in R.sample(conectadas, 8):
        linhas = db.query(MockCatalogoRemoto).filter_by(merchant_id=loja.merchant_id).all()
        alvo = R.choice(linhas)
        p = copy.deepcopy(alvo.payload)
        if R.random() < 0.5:
            p["item"]["price"]["value"] = round(p["item"]["price"]["value"] * 1.1, 2)
        else:
            p["item"]["status"] = "UNAVAILABLE" if p["item"]["status"] == "AVAILABLE" else "AVAILABLE"
        alvo.payload = p

    # --- avisos historicos ---
    tipos = [
        ("preco", "Preco alterado: {item}", "R$ {a} -> R$ {b}"),
        ("status", "Status alterado: {item}", "a venda -> pausado"),
        ("status", "Status alterado: {item}", "pausado -> a venda"),
        ("descricao", "Descricao alterada: {item}", "texto revisado"),
        ("nome", "Nome alterado: {item}", "{item} -> {item} (novo)"),
        ("operacao", "Operacao: pausa", "Pausa criada no Portal do Parceiro"),
    ]
    editores = [admin] + gestores
    itens_por_loja = {}
    for it in db.query(Item.loja_id, Item.nome).all():
        itens_por_loja.setdefault(it[0], []).append(it[1])
    avisos = []
    for k in range(214):
        loja = R.choice(conectadas)
        tipo, titulo, detalhe = R.choice(tipos)
        item = R.choice(itens_por_loja.get(loja.id, ["Item"]))
        a = round(R.uniform(10, 60), 2)
        locus = tipo != "operacao" and R.random() < 0.55
        autor = None
        if locus:
            candidatos = [e for e in editores if e.papel == "admin" or e.id == loja.gestor_id]
            autor = R.choice(candidatos)
        avisos.append(Aviso(
            loja_id=loja.id, tipo=tipo, titulo=titulo.format(item=item),
            detalhe=detalhe.format(item=item, a=f"{a:.2f}".replace(".", ","), b=f"{a * 1.08:.2f}".replace(".", ",")),
            origem="LOCUS" if locus else "EXTERNO", autor_id=autor.id if autor else None,
            criado_em=agora - timedelta(minutes=R.randint(60, 60 * 24 * 30)),
        ))
    db.add_all(avisos)
    db.flush()
    # Avisos mais antigos ja lidos pelo admin.
    for a in sorted(avisos, key=lambda x: x.criado_em)[:150]:
        db.add(AvisoLido(aviso_id=a.id, usuario_id=admin.id))

    n_cx = 0
    if com_metricas:
        db.flush()
        from app.cx import gerar_demo  # noqa: PLC0415

        n_cx = gerar_demo(db)
    db.commit()
    db.close()
    return (
        f"Seed ok: {len(lojas)} lojas, {n_cx} avaliacoes de clientes, {len(gestores)} gestores, {len(lojas) * 365 if com_metricas else 0} metricas diarias, "
        f"{total_itens} itens de catalogo, {len(avisos)} avisos. "
        f"Acessos: isaac@{DOMINIO} (admin), daniel@{DOMINIO} (gestor), karolaine@{DOMINIO} (leitura)"
    )


if __name__ == "__main__":
    main()
