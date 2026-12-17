"""Experiencia do cliente (CX): avaliacoes dos pedidos, motivos e respostas.

Regras de leitura:
- CSAT = parcela de avaliacoes 4 e 5 estrelas.
- Detrator = avaliacao de 1 a 3 estrelas (a nota que derruba a loja no ranking do iFood).
- Taxa de resposta conta so avaliacoes com comentario: sem comentario nao ha o que responder.
- Loja so entra no ranking de CX com pelo menos MIN_AVALIACOES no periodo, para uma
  avaliacao isolada nao pintar a loja de vermelho.
"""
from __future__ import annotations

import random
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from .models import AvaliacaoCliente, Loja, MetricaDiaria, agora

MIN_AVALIACOES = 5

NEGATIVOS = {
    "atraso": "Atraso na entrega",
    "fria": "Comida fria",
    "faltou_item": "Faltou item",
    "pedido_errado": "Pedido errado",
    "embalagem": "Embalagem / vazamento",
    "qualidade": "Sabor ou qualidade",
    "porcao": "Porção pequena",
    "preco": "Preço alto",
    "entregador": "Entregador",
}
POSITIVOS = {
    "sabor": "Sabor",
    "rapidez": "Entrega rápida",
    "embalagem_boa": "Embalagem caprichada",
    "porcao_boa": "Porção generosa",
    "atendimento": "Atendimento",
}
ROTULOS = {**NEGATIVOS, **POSITIVOS}

COMENTARIOS = {
    "atraso": ["Demorou mais de uma hora pra chegar.", "O tempo prometido era 40 min e chegou com quase 1h30.", "Atrasou muito, ja tinha desistido."],
    "fria": ["Chegou tudo frio.", "A comida chegou gelada, deu pra ver que ficou parada.", "Batata murcha e fria."],
    "faltou_item": ["Faltou o refrigerante do combo.", "Pedi dois e veio um so.", "Nao veio o molho que paguei a parte."],
    "pedido_errado": ["Veio o sabor errado.", "Pedi sem cebola e veio com cebola.", "Trocaram meu pedido com outro."],
    "embalagem": ["Chegou tudo virado e vazando na sacola.", "A tampa abriu e sujou tudo.", "Embalagem amassada."],
    "qualidade": ["Nao estava gostoso como das outras vezes.", "Carne passada do ponto.", "Achei sem sabor."],
    "porcao": ["Porcao bem menor que a foto.", "Muito pouco pelo preco.", "Veio pela metade do copo."],
    "preco": ["Caro pelo que entrega.", "Subiu muito o preco."],
    "entregador": ["Entregador mal educado.", "O entregador nao quis subir.", "Entregador ligou varias vezes sem achar o endereco."],
    "sabor": ["Muito gostoso!", "Melhor da cidade, sempre peco.", "Sabor incrivel, recomendo."],
    "rapidez": ["Chegou super rapido.", "Entrega antes do previsto, parabens."],
    "embalagem_boa": ["Embalagem caprichada, chegou perfeito.", "Tudo bem fechado e quentinho."],
    "porcao_boa": ["Porcao generosa, serve dois.", "Veio bem servido."],
    "atendimento": ["Mandaram um bilhetinho, adorei.", "Atendimento nota 10."],
}

RESPOSTAS = {
    "atraso": "Oi, {cliente}! Pedimos desculpas pela demora. Ja revisamos nosso tempo de preparo para que isso nao se repita. Esperamos te atender melhor na proxima!",
    "fria": "Oi, {cliente}! Sentimos muito que seu pedido chegou frio. Estamos ajustando a embalagem e a saida dos pedidos para manter a temperatura. Conta com a gente na proxima!",
    "faltou_item": "Oi, {cliente}! Pedimos desculpas pelo item que faltou. Ja reforcamos a conferencia antes da saida. Fale com a gente pelo chat do pedido para resolvermos.",
    "pedido_errado": "Oi, {cliente}! Sentimos muito pela troca no seu pedido. Reforcamos a conferencia das observacoes. Fale com a gente pelo chat para compensarmos.",
    "embalagem": "Oi, {cliente}! Pedimos desculpas pelo estado em que o pedido chegou. Estamos trocando a embalagem para evitar vazamentos.",
    "qualidade": "Oi, {cliente}! Obrigado pelo retorno sincero. Vamos revisar o preparo com a equipe para manter o padrao que voce conhece.",
    "porcao": "Oi, {cliente}! Obrigado pelo retorno. Vamos rever a montagem para que a porcao siga o que mostramos no cardapio.",
    "preco": "Oi, {cliente}! Obrigado pelo retorno. Fique de olho nas nossas promocoes da semana no app!",
    "entregador": "Oi, {cliente}! Sentimos muito pela experiencia com a entrega. Ja repassamos ao iFood para tratativa.",
    "_positivo": "Oi, {cliente}! Muito obrigado pela avaliacao! Ficamos felizes que voce gostou. Ate o proximo pedido!",
    "_neutro": "Oi, {cliente}! Obrigado pela avaliacao. Se algo nao saiu como esperado, conta pra gente pelo chat do pedido.",
}

PRIMEIROS = ["Ana", "Joao", "Marcos", "Patricia", "Rafael", "Luciana", "Pedro", "Juliana", "Carlos", "Renata", "Tiago",
             "Camila", "Eduardo", "Aline", "Rodrigo", "Vanessa", "Bruno", "Leticia", "Felipe", "Mariana", "Larissa", "Diego"]


def sugestao_resposta(av: AvaliacaoCliente) -> str:
    cliente = (av.cliente or "").split(" ")[0] or "tudo bem"
    negativos = [m for m in av.motivos or [] if m in NEGATIVOS]
    if negativos:
        chave = negativos[0]
    elif av.nota >= 4:
        chave = "_positivo"
    else:
        chave = "_neutro"
    return RESPOSTAS[chave].format(cliente=cliente)


# ---------------------------------------------------------------- geracao (demo)

def gerar_demo(db: Session, dias: int = 60) -> int:
    """Gera avaliacoes coerentes com as metricas ja carregadas (volume e nota por dia).

    Deterministico por loja. Usado pelo seed local e pelo botao de demonstracao.
    """
    ref = db.scalar(select(func.max(MetricaDiaria.data)))
    if ref is None:
        return 0
    inicio = ref - timedelta(days=dias - 1)
    lojas = list(db.scalars(select(Loja).order_by(Loja.id)))
    dia_a_dia: dict[int, list[tuple]] = defaultdict(list)
    for loja_id, d, n, soma in db.execute(
        select(MetricaDiaria.loja_id, MetricaDiaria.data, MetricaDiaria.avaliacoes, MetricaDiaria.avaliacao_soma)
        .where(MetricaDiaria.data >= inicio, MetricaDiaria.data <= ref)
    ):
        dia_a_dia[loja_id].append((d, n, soma))

    linhas = []
    momento = agora()
    for loja in lojas:
        r = random.Random(50_000 + loja.id)
        responde = r.uniform(0.25, 0.95)  # disciplina de resposta da loja
        problema = r.choice(list(NEGATIVOS))  # o calcanhar de aquiles da loja
        for d, n, soma in sorted(dia_a_dia.get(loja.id, [])):
            if not n:
                continue
            media = soma / n
            k = min(6, max(0, round(n * 0.25 + r.uniform(-0.5, 0.5))))
            for _ in range(k):
                nota = int(min(5, max(1, round(r.gauss(media + 0.15, 0.85)))))
                motivos: list[str] = []
                if nota <= 3:
                    motivos.append(problema if r.random() < 0.45 else r.choice(list(NEGATIVOS)))
                    if r.random() < 0.3:
                        extra = r.choice(list(NEGATIVOS))
                        if extra not in motivos:
                            motivos.append(extra)
                elif r.random() < 0.55:
                    motivos.append(r.choice(list(POSITIVOS)))
                comentario = ""
                if motivos and r.random() < (0.85 if nota <= 3 else 0.5):
                    comentario = r.choice(COMENTARIOS[motivos[0]])
                criada = datetime(d.year, d.month, d.day, r.choice([11, 12, 13, 19, 20, 21, 22]), r.randint(0, 59))
                resposta, resp_em, resp_por = "", None, None
                idade_h = (momento - criada).total_seconds() / 3600
                if comentario and r.random() < responde * (1 if idade_h > 48 else 0.4):
                    horas = min(idade_h - 0.5, r.expovariate(1 / 11))
                    if horas > 0.2:
                        resp_em = criada + timedelta(hours=horas)
                        resp_por = loja.gestor_id
                        modelo = AvaliacaoCliente(cliente=r.choice(PRIMEIROS), nota=nota, motivos=motivos)
                        resposta = sugestao_resposta(modelo)
                linhas.append({
                    "loja_id": loja.id, "ifood_id": f"rv-{loja.id}-{len(linhas)}", "pedido_codigo": f"#{r.randint(1000, 9999)}",
                    "cliente": f"{r.choice(PRIMEIROS)} {chr(65 + r.randint(0, 25))}.", "criada_em": criada, "nota": nota,
                    "comentario": comentario, "motivos": motivos, "resposta": resposta, "respondida_em": resp_em,
                    "respondida_por_id": resp_por,
                })
    for k in range(0, len(linhas), 2000):
        db.execute(insert(AvaliacaoCliente), linhas[k:k + 2000])
    return len(linhas)


# ---------------------------------------------------------------- leitura

def _taxas(rows) -> dict:
    total = len(rows)
    notas = [r.nota for r in rows]
    com_coment = [r for r in rows if r.comentario]
    respondidas = [r for r in com_coment if r.respondida_em]
    tempos = [(r.respondida_em - r.criada_em).total_seconds() / 3600 for r in respondidas]
    return {
        "total": total,
        "nota": round(statistics.fmean(notas), 2) if notas else None,
        "csat": round(sum(1 for n in notas if n >= 4) / total, 4) if total else None,
        "detratores": round(sum(1 for n in notas if n <= 3) / total, 4) if total else None,
        "com_comentario": len(com_coment),
        "taxa_resposta": round(len(respondidas) / len(com_coment), 4) if com_coment else None,
        "tempo_resposta_h": round(statistics.median(tempos), 1) if tempos else None,
        "sem_resposta": len(com_coment) - len(respondidas),
        "sem_resposta_negativas": sum(1 for r in com_coment if not r.respondida_em and r.nota <= 3),
    }


def _var(a, b):
    if a is None or not b:
        return None
    return round((a - b) / b, 4)


def resumo(db: Session, lojas: list[Loja], dias: int, loja_id: int | None = None) -> dict:
    ids = [l.id for l in lojas] if loja_id is None else [loja_id]
    ref_dt = db.scalar(select(func.max(AvaliacaoCliente.criada_em)).where(AvaliacaoCliente.loja_id.in_(ids))) if ids else None
    vazio = {"vazio": True, "dias": dias}
    if ref_dt is None:
        return vazio
    fim = ref_dt.replace(hour=23, minute=59, second=59)
    ini = fim - timedelta(days=dias)
    ini_ant = ini - timedelta(days=dias)
    rows = db.execute(
        select(
            AvaliacaoCliente.loja_id, AvaliacaoCliente.criada_em, AvaliacaoCliente.nota, AvaliacaoCliente.motivos,
            AvaliacaoCliente.comentario, AvaliacaoCliente.respondida_em,
        ).where(AvaliacaoCliente.loja_id.in_(ids), AvaliacaoCliente.criada_em > ini_ant, AvaliacaoCliente.criada_em <= fim)
    ).all()
    atual = [r for r in rows if r.criada_em > ini]
    anterior = [r for r in rows if r.criada_em <= ini]
    k_at, k_ant = _taxas(atual), _taxas(anterior)

    dist = Counter(r.nota for r in atual)
    neg_at = Counter(m for r in atual for m in (r.motivos or []) if m in NEGATIVOS)
    neg_ant = Counter(m for r in anterior for m in (r.motivos or []) if m in NEGATIVOS)
    pos_at = Counter(m for r in atual for m in (r.motivos or []) if m in POSITIVOS)
    n_det = sum(1 for r in atual if r.nota <= 3) or 1
    n_pos = sum(1 for r in atual if r.nota >= 4) or 1

    # serie semanal (semana termina no dia de referencia)
    semanas: dict[int, list[int]] = defaultdict(list)
    for r in atual:
        semanas[(fim - r.criada_em).days // 7].append(r.nota)
    serie = [
        {"semana_fim": (fim - timedelta(days=7 * s)).date().isoformat(), "nota": round(statistics.fmean(v), 2), "total": len(v)}
        for s, v in sorted(semanas.items(), reverse=True)
    ]

    nomes = {l.id: l for l in lojas}
    por_loja: dict[int, list] = defaultdict(list)
    for r in atual:
        por_loja[r.loja_id].append(r)
    ant_loja: dict[int, list] = defaultdict(list)
    for r in anterior:
        ant_loja[r.loja_id].append(r)
    ranking = []
    for lid, lst in por_loja.items():
        if len(lst) < MIN_AVALIACOES or lid not in nomes:
            continue
        t = _taxas(lst)
        principal = Counter(m for r in lst for m in (r.motivos or []) if m in NEGATIVOS).most_common(1)
        nota_ant = _taxas(ant_loja[lid])["nota"] if ant_loja.get(lid) else None
        l = nomes[lid]
        ranking.append({
            "loja_id": lid, "nome": l.nome, "uf": l.uf, "cidade": l.cidade, "gestor": l.gestor.nome if l.gestor else None,
            **{k: t[k] for k in ("total", "nota", "detratores", "taxa_resposta", "sem_resposta", "sem_resposta_negativas")},
            "nota_anterior": nota_ant, "variacao_nota": round(t["nota"] - nota_ant, 2) if nota_ant is not None else None,
            "motivo_principal": ROTULOS[principal[0][0]] if principal else None,
        })
    ranking.sort(key=lambda x: (x["nota"], -x["total"]))

    return {
        "vazio": False,
        "dias": dias,
        "periodo": {"de": ini.date().isoformat(), "ate": fim.date().isoformat()},
        "kpis": k_at,
        "anterior": k_ant,
        "variacao": {k: _var(k_at[k], k_ant[k]) for k in ("nota", "csat", "detratores", "taxa_resposta", "tempo_resposta_h", "total")},
        "distribuicao": [{"nota": n, "total": dist.get(n, 0)} for n in (5, 4, 3, 2, 1)],
        "motivos_negativos": [
            {"chave": m, "rotulo": NEGATIVOS[m], "total": q, "pct": round(q / n_det, 4), "variacao": _var(q, neg_ant.get(m, 0))}
            for m, q in neg_at.most_common()
        ],
        "motivos_positivos": [
            {"chave": m, "rotulo": POSITIVOS[m], "total": q, "pct": round(q / n_pos, 4)} for m, q in pos_at.most_common()
        ],
        "serie": serie,
        "lojas": ranking,
    }
