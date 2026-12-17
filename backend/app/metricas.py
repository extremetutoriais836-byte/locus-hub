"""Indicadores e semaforo.

Semaforo que nao mente:
- Loja fechada fora do horario e expediente encerrado, nao incidente.
- Queda so conta quando o faturamento dos ultimos 7 dias cai pelo menos 8% E fica
  pelo menos 1,3 desvio-padrao abaixo da media das 12 semanas anteriores DAQUELA loja.
  Assim uma loja volatil (barraca de praia) nao vive em alerta e uma loja estavel
  (marmitaria) acusa queda menor.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Loja, MetricaDiaria, Usuario

QUEDA_MIN = 0.08
DESVIOS_MIN = 1.3
QUEDA_CRITICA = 0.15
CANCEL_ATENCAO = 0.05
CANCEL_CRITICO = 0.10
NOTA_ATENCAO = 4.3

OPERACAO_CRITICA = {
    "penalidade": "Penalidade do iFood: a loja foi suspensa pela plataforma",
    "repasse_bloqueado": "Repasse bloqueado: pendencia financeira impede a loja de abrir",
    "pdv_desconectado": "PDV desconectado: o sistema de pedidos da loja parou de responder",
}
OPERACAO_ATENCAO = {"pausa": "Pausa ativa no iFood (reversivel)"}
OPERACAO_NEUTRA = {"fechada_expediente": "Fechada fora do expediente", "aberta": "Aberta"}

ORDEM_GRAVIDADE = {"critico": 0, "atencao": 1, "ok": 2}


def data_referencia(db: Session) -> date:
    d = db.scalar(select(func.max(MetricaDiaria.data)))
    return d or (date.today() - timedelta(days=1))


@dataclass
class Avaliacao:
    loja_id: int
    nivel: str = "ok"
    motivos: list[str] = field(default_factory=list)
    fat_7d: float = 0.0
    media_12s: float = 0.0
    queda: float = 0.0
    desvios: float = 0.0
    cancel_7d: float = 0.0
    nota_7d: float | None = None
    pontos: float = 0.0  # para ordenar dentro do mesmo nivel


def _subir(av: Avaliacao, nivel: str):
    if ORDEM_GRAVIDADE[nivel] < ORDEM_GRAVIDADE[av.nivel]:
        av.nivel = nivel


def avaliar_lojas(db: Session, lojas: list[Loja]) -> dict[int, Avaliacao]:
    if not lojas:
        return {}
    ref = data_referencia(db)
    inicio = ref - timedelta(days=7 * 13 - 1)
    ids = [l.id for l in lojas]
    linhas = db.execute(
        select(
            MetricaDiaria.loja_id, MetricaDiaria.data, MetricaDiaria.faturamento, MetricaDiaria.pedidos,
            MetricaDiaria.cancelados, MetricaDiaria.avaliacao_soma, MetricaDiaria.avaliacoes,
        ).where(MetricaDiaria.loja_id.in_(ids), MetricaDiaria.data >= inicio, MetricaDiaria.data <= ref)
    ).all()

    semanas: dict[int, list[float]] = defaultdict(lambda: [0.0] * 13)
    ped7: dict[int, int] = defaultdict(int)
    can7: dict[int, int] = defaultdict(int)
    nota_soma: dict[int, float] = defaultdict(float)
    nota_n: dict[int, int] = defaultdict(int)
    for loja_id, d, fat, ped, can, asoma, an in linhas:
        idx = (ref - d).days // 7  # 0 = ultimos 7 dias
        semanas[loja_id][idx] += fat
        if idx == 0:
            ped7[loja_id] += ped
            can7[loja_id] += can
            nota_soma[loja_id] += asoma
            nota_n[loja_id] += an

    saida: dict[int, Avaliacao] = {}
    for loja in lojas:
        av = Avaliacao(loja.id)
        s = semanas.get(loja.id, [0.0] * 13)
        atual, hist = s[0], s[1:13]
        av.fat_7d = atual
        if any(hist):
            media = statistics.fmean(hist)
            dp = statistics.pstdev(hist) or 1.0
            av.media_12s = media
            av.queda = (media - atual) / media if media else 0.0
            av.desvios = (media - atual) / dp
            if av.queda >= QUEDA_MIN and av.desvios >= DESVIOS_MIN:
                nivel = "critico" if av.queda >= QUEDA_CRITICA else "atencao"
                _subir(av, nivel)
                av.motivos.append(
                    f"Faturamento caiu {av.queda:.0%} na semana ({av.desvios:.1f} desvios abaixo da media de 12 semanas)"
                )
                av.pontos += av.queda * 100

        total = ped7.get(loja.id, 0)
        if total:
            av.cancel_7d = can7.get(loja.id, 0) / total
            if av.cancel_7d >= CANCEL_CRITICO:
                _subir(av, "critico")
                av.motivos.append(f"Cancelamento de {av.cancel_7d:.0%} nos ultimos 7 dias")
                av.pontos += av.cancel_7d * 100
            elif av.cancel_7d >= CANCEL_ATENCAO:
                _subir(av, "atencao")
                av.motivos.append(f"Cancelamento de {av.cancel_7d:.0%} nos ultimos 7 dias")
                av.pontos += av.cancel_7d * 50
        if nota_n.get(loja.id):
            av.nota_7d = nota_soma[loja.id] / nota_n[loja.id]
            if av.nota_7d < NOTA_ATENCAO:
                _subir(av, "atencao")
                av.motivos.append(f"Nota media de {av.nota_7d:.1f} nas avaliacoes da semana")
                av.pontos += (5 - av.nota_7d) * 10

        st = loja.status_operacao
        if st in OPERACAO_CRITICA:
            _subir(av, "critico")
            av.motivos.insert(0, OPERACAO_CRITICA[st] + (f" ({loja.status_detalhe})" if loja.status_detalhe else ""))
            av.pontos += 1000
        elif st in OPERACAO_ATENCAO:
            _subir(av, "atencao")
            av.motivos.insert(0, OPERACAO_ATENCAO[st] + (f" ({loja.status_detalhe})" if loja.status_detalhe else ""))
            av.pontos += 30
        saida[loja.id] = av
    return saida


def _agregado(db: Session, ids: list[int], de: date, ate: date) -> dict:
    if not ids:
        return {"faturamento": 0.0, "pedidos": 0, "cancelados": 0, "ticket": 0.0, "cancelamento": 0.0, "nota": None, "avaliacoes": 0}
    r = db.execute(
        select(
            func.coalesce(func.sum(MetricaDiaria.faturamento), 0),
            func.coalesce(func.sum(MetricaDiaria.pedidos), 0),
            func.coalesce(func.sum(MetricaDiaria.cancelados), 0),
            func.coalesce(func.sum(MetricaDiaria.avaliacao_soma), 0),
            func.coalesce(func.sum(MetricaDiaria.avaliacoes), 0),
        ).where(MetricaDiaria.loja_id.in_(ids), MetricaDiaria.data >= de, MetricaDiaria.data <= ate)
    ).one()
    fat, ped, can, asoma, an = float(r[0]), int(r[1]), int(r[2]), float(r[3]), int(r[4])
    return {
        "faturamento": round(fat, 2),
        "pedidos": ped,
        "cancelados": can,
        "ticket": round(fat / ped, 2) if ped else 0.0,
        "cancelamento": round(can / ped, 4) if ped else 0.0,
        "nota": round(asoma / an, 2) if an else None,
        "avaliacoes": an,
    }


def _variacao(atual: float | None, anterior: float | None) -> float | None:
    if not anterior or atual is None:
        return None
    return round((atual - anterior) / anterior, 4)


def resumo_periodo(db: Session, ids: list[int], dias: int = 30) -> dict:
    ref = data_referencia(db)
    de = ref - timedelta(days=dias - 1)
    atual = _agregado(db, ids, de, ref)
    anterior = _agregado(db, ids, de - timedelta(days=dias), de - timedelta(days=1))
    return {
        "periodo": {"de": de.isoformat(), "ate": ref.isoformat(), "dias": dias},
        "atual": atual,
        "anterior": anterior,
        "variacao": {k: _variacao(atual[k], anterior[k]) for k in ("faturamento", "pedidos", "ticket", "cancelamento", "nota")},
    }


def serie_diaria(db: Session, ids: list[int], dias: int = 90) -> list[dict]:
    if not ids:
        return []
    ref = data_referencia(db)
    de = ref - timedelta(days=dias - 1)
    linhas = db.execute(
        select(MetricaDiaria.data, func.sum(MetricaDiaria.faturamento), func.sum(MetricaDiaria.pedidos))
        .where(MetricaDiaria.loja_id.in_(ids), MetricaDiaria.data >= de, MetricaDiaria.data <= ref)
        .group_by(MetricaDiaria.data)
        .order_by(MetricaDiaria.data)
    ).all()
    return [{"data": d.isoformat(), "faturamento": round(float(f), 2), "pedidos": int(p)} for d, f, p in linhas]


def ranking_lojas(db: Session, lojas: list[Loja], dias: int = 30) -> list[dict]:
    if not lojas:
        return []
    ref = data_referencia(db)
    de = ref - timedelta(days=dias - 1)
    de_ant = de - timedelta(days=dias)
    ids = [l.id for l in lojas]
    atual = dict(
        db.execute(
            select(MetricaDiaria.loja_id, func.sum(MetricaDiaria.faturamento))
            .where(MetricaDiaria.loja_id.in_(ids), MetricaDiaria.data >= de, MetricaDiaria.data <= ref)
            .group_by(MetricaDiaria.loja_id)
        ).all()
    )
    pedidos = dict(
        db.execute(
            select(MetricaDiaria.loja_id, func.sum(MetricaDiaria.pedidos))
            .where(MetricaDiaria.loja_id.in_(ids), MetricaDiaria.data >= de, MetricaDiaria.data <= ref)
            .group_by(MetricaDiaria.loja_id)
        ).all()
    )
    anterior = dict(
        db.execute(
            select(MetricaDiaria.loja_id, func.sum(MetricaDiaria.faturamento))
            .where(MetricaDiaria.loja_id.in_(ids), MetricaDiaria.data >= de_ant, MetricaDiaria.data < de)
            .group_by(MetricaDiaria.loja_id)
        ).all()
    )
    saida = []
    for l in lojas:
        f = float(atual.get(l.id) or 0)
        p = int(pedidos.get(l.id) or 0)
        saida.append(
            {
                "loja_id": l.id,
                "nome": l.nome,
                "uf": l.uf,
                "gestor": l.gestor.nome if l.gestor else None,
                "faturamento": round(f, 2),
                "pedidos": p,
                "ticket": round(f / p, 2) if p else 0.0,
                "variacao": _variacao(f, float(anterior.get(l.id) or 0)),
            }
        )
    saida.sort(key=lambda x: x["faturamento"], reverse=True)
    return saida


def por_gestor(db: Session, dias: int = 30) -> list[dict]:
    gestores = db.scalars(select(Usuario).where(Usuario.papel == "gestor").order_by(Usuario.nome)).all()
    saida = []
    for g in gestores:
        lojas = db.scalars(select(Loja).where(Loja.gestor_id == g.id)).all()
        ids = [l.id for l in lojas]
        r = resumo_periodo(db, ids, dias)
        sem = avaliar_lojas(db, list(lojas))
        cont = {"critico": 0, "atencao": 0, "ok": 0}
        for a in sem.values():
            cont[a.nivel] += 1
        saida.append({"gestor_id": g.id, "gestor": g.nome, "lojas": len(ids), "semaforo": cont, **r})
    return saida
