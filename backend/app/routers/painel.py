"""Panorama (admin), dashboard do gestor, fila de trabalho e mapa de calor."""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, selectinload

from .. import metricas
from ..db import get_db
from ..escopo import escopo_lojas, loja_ou_404
from ..geo import coordenadas
from ..models import Loja, Usuario
from ..security import qualquer_papel, so_admin

router = APIRouter(prefix="/api", tags=["painel"])

STATUS_CURTO = {
    "aberta": "Aberta", "fechada_expediente": "Fora do expediente", "pausa": "Pausa",
    "pdv_desconectado": "PDV desconectado", "penalidade": "Penalidade iFood", "repasse_bloqueado": "Repasse bloqueado",
}


def _lojas(db: Session, u: Usuario) -> list[Loja]:
    return list(db.scalars(escopo_lojas(u).options(selectinload(Loja.gestor)).order_by(Loja.nome)))


def _contagem(av: dict) -> dict:
    c = {"critico": 0, "atencao": 0, "ok": 0}
    for a in av.values():
        c[a.nivel] += 1
    return c


@router.get("/panorama")
def panorama(dias: int = Query(30, ge=7, le=180), db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    lojas = _lojas(db, u)
    ids = [l.id for l in lojas]
    av = metricas.avaliar_lojas(db, lojas)
    return {
        "resumo": metricas.resumo_periodo(db, ids, dias),
        "semaforo": _contagem(av),
        "serie": metricas.serie_diaria(db, ids, 90),
        "por_gestor": metricas.por_gestor(db, lojas, av, dias),
        "ranking": metricas.ranking_lojas(db, lojas, dias),
        "total_lojas": len(lojas),
    }


@router.get("/dashboard")
def dashboard(dias: int = Query(30, ge=7, le=180), db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    lojas = _lojas(db, u)
    ids = [l.id for l in lojas]
    return {
        "resumo": metricas.resumo_periodo(db, ids, dias),
        "semaforo": _contagem(metricas.avaliar_lojas(db, lojas)),
        "serie": metricas.serie_diaria(db, ids, 90),
        "ranking": metricas.ranking_lojas(db, lojas, dias),
        "total_lojas": len(lojas),
    }


@router.get("/fila")
def fila(nivel: str | None = None, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    lojas = _lojas(db, u)
    av = metricas.avaliar_lojas(db, lojas)
    saida = []
    for l in lojas:
        a = av[l.id]
        if nivel and a.nivel != nivel:
            continue
        saida.append(
            {
                "loja_id": l.id, "nome": l.nome, "uf": l.uf, "cidade": l.cidade, "gestor": l.gestor.nome if l.gestor else None,
                "nivel": a.nivel, "motivos": a.motivos or ["Sem pendencias"],
                "status_operacao": l.status_operacao,
                "status_texto": STATUS_CURTO.get(l.status_operacao, l.status_operacao),
                "fat_7d": round(a.fat_7d, 2), "queda": round(a.queda, 4), "desvios": round(a.desvios, 2),
                "cancelamento_7d": round(a.cancel_7d, 4), "nota_7d": round(a.nota_7d, 2) if a.nota_7d else None,
                "_pontos": a.pontos,
            }
        )
    saida.sort(key=lambda x: (metricas.ORDEM_GRAVIDADE[x["nivel"]], -x["_pontos"], x["nome"]))
    for s in saida:
        s.pop("_pontos")
    return {"itens": saida, "contagem": _contagem(av)}


@router.get("/lojas")
def lojas(db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    return [
        {
            "id": l.id, "nome": l.nome, "uf": l.uf, "cidade": l.cidade, "segmento": l.segmento,
            "gestor_id": l.gestor_id, "gestor": l.gestor.nome if l.gestor else None,
            "status_conexao": l.status_conexao, "status_operacao": l.status_operacao,
            "sincronizada_em": l.sincronizada_em.isoformat() if l.sincronizada_em else None,
        }
        for l in _lojas(db, u)
    ]


@router.get("/lojas/{loja_id}")
def loja_detalhe(loja_id: int, dias: int = Query(30, ge=7, le=180), db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    l = loja_ou_404(db, u, loja_id)
    a = metricas.avaliar_lojas(db, [l])[l.id]
    return {
        "id": l.id, "nome": l.nome, "merchant_id": l.merchant_id, "uf": l.uf, "cidade": l.cidade, "segmento": l.segmento,
        "gestor": l.gestor.nome if l.gestor else None, "status_conexao": l.status_conexao,
        "status_operacao": l.status_operacao, "status_detalhe": l.status_detalhe,
        "horario": {"abre": l.horario_abre, "fecha": l.horario_fecha},
        "status_texto": STATUS_CURTO.get(l.status_operacao, l.status_operacao),
        "responsavel": l.responsavel_nome, "whatsapp": l.responsavel_whatsapp,
        "sincronizada_em": l.sincronizada_em.isoformat() if l.sincronizada_em else None,
        "semaforo": {"nivel": a.nivel, "motivos": a.motivos},
        "resumo": metricas.resumo_periodo(db, [l.id], dias),
        "serie": metricas.serie_diaria(db, [l.id], 90),
    }


@router.get("/mapa-calor")
def mapa_calor(dias: int = Query(30, ge=7, le=180), db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    lojas = _lojas(db, u)
    ranking = metricas.ranking_lojas(db, lojas, dias)
    av = metricas.avaliar_lojas(db, lojas)
    por_uf: dict[str, dict] = defaultdict(lambda: {"lojas": 0, "faturamento": 0.0, "pedidos": 0, "critico": 0, "atencao": 0, "ok": 0})
    for r in ranking:
        e = por_uf[r["uf"]]
        e["lojas"] += 1
        e["faturamento"] += r["faturamento"]
        e["pedidos"] += r["pedidos"]
        e[av[r["loja_id"]].nivel] += 1
    # Intensidade calculada no servidor: denominador e o maior faturamento ENTRE OS
    # ESTADOS QUE ESTE USUARIO ENXERGA.
    maior = max((e["faturamento"] for e in por_uf.values()), default=0) or 1
    estados = [
        {"uf": uf, **e, "faturamento": round(e["faturamento"], 2), "intensidade": round(e["faturamento"] / maior, 4)}
        for uf, e in sorted(por_uf.items())
    ]
    return {"estados": estados, "total_lojas": len(lojas), "dias": dias}


@router.get("/mapa")
def mapa(dias: int = Query(30, ge=7, le=180), db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    """Uma linha por loja, com ponto no mapa, semaforo e indicadores do periodo."""
    lojas = _lojas(db, u)
    av = metricas.avaliar_lojas(db, lojas)
    rank = {r["loja_id"]: r for r in metricas.ranking_lojas(db, lojas, dias)}
    saida = []
    for l in lojas:
        a, r = av[l.id], rank.get(l.id, {})
        lat, lon = coordenadas(l.id, l.cidade, l.uf)
        saida.append({
            "loja_id": l.id, "nome": l.nome, "cidade": l.cidade, "uf": l.uf, "segmento": l.segmento,
            "gestor": l.gestor.nome if l.gestor else None, "lat": lat, "lon": lon,
            "nivel": a.nivel, "motivo": a.motivos[0] if a.motivos else "Sem pendências",
            "status_texto": STATUS_CURTO.get(l.status_operacao, l.status_operacao),
            "faturamento": r.get("faturamento", 0.0), "pedidos": r.get("pedidos", 0), "ticket": r.get("ticket", 0.0),
            "variacao": r.get("variacao"), "nota_7d": round(a.nota_7d, 2) if a.nota_7d else None,
            "cancelamento_7d": round(a.cancel_7d, 4),
        })
    return {"lojas": saida, "dias": dias, "total_lojas": len(lojas)}
