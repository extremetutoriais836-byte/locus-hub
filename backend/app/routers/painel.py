"""Panorama (admin), dashboard do gestor, fila de trabalho e mapa de calor."""
from __future__ import annotations

from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import acompanhamento, metricas
from ..db import get_db
from ..escopo import escopo_lojas, loja_ou_404
from ..geo import coordenadas
from ..models import Anotacao, Aviso, AvisoLido, Loja, Usuario
from ..security import qualquer_papel, quem_edita, so_admin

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


def _fila(db: Session, lojas: list[Loja], av: dict, nivel: str | None = None) -> list[dict]:
    """Lojas em ordem de gravidade, com o motivo, o que fazer e quem ja esta cuidando."""
    sit = acompanhamento.situacoes(db, [l.id for l in lojas if av[l.id].nivel != "ok"])
    saida = []
    for l in lojas:
        a = av[l.id]
        if nivel and a.nivel != nivel:
            continue
        s = sit.get(l.id, {})
        saida.append(
            {
                "loja_id": l.id, "nome": l.nome, "uf": l.uf, "cidade": l.cidade, "segmento": l.segmento,
                "gestor": l.gestor.nome if l.gestor else None,
                "nivel": a.nivel, "motivos": a.motivos or ["Sem pendências"], "passos": a.passos,
                "status_operacao": l.status_operacao,
                "status_texto": STATUS_CURTO.get(l.status_operacao, l.status_operacao),
                "status_conexao": l.status_conexao,
                "responsavel": l.responsavel_nome, "whatsapp": l.responsavel_whatsapp,
                "fat_7d": round(a.fat_7d, 2), "media_semanal": round(a.media_12s, 2), "queda": round(a.queda, 4),
                "cancelamento_7d": round(a.cancel_7d, 4), "nota_7d": round(a.nota_7d, 2) if a.nota_7d else None,
                "atendimento": s.get("em_andamento"), "ultima_nota": s.get("ultima_nota"), "concluido": s.get("concluido"),
                "_pontos": a.pontos,
            }
        )
    saida.sort(key=lambda x: (metricas.ORDEM_GRAVIDADE[x["nivel"]], -x["_pontos"], x["nome"]))
    for s in saida:
        s.pop("_pontos")
    return saida


@router.get("/fila")
def fila(nivel: str | None = None, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    lojas = _lojas(db, u)
    av = metricas.avaliar_lojas(db, lojas)
    return {"itens": _fila(db, lojas, av, nivel), "contagem": _contagem(av)}


@router.get("/inicio")
def inicio(db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    """Tudo o que a tela inicial precisa numa chamada so: por onde comecar, o que mudou
    e como a carteira foi na semana."""
    lojas = _lojas(db, u)
    ids = [l.id for l in lojas]
    av = metricas.avaliar_lojas(db, lojas)
    itens = [f for f in _fila(db, lojas, av) if f["nivel"] != "ok"]

    lidos = select(AvisoLido.aviso_id).where(AvisoLido.usuario_id == u.id)
    base = select(Aviso).where(Aviso.loja_id.in_(ids), Aviso.id.not_in(lidos)) if ids else None
    nao_lidos, recentes = 0, []
    if base is not None:
        nao_lidos = db.scalar(base.with_only_columns(func.count(Aviso.id))) or 0
        recentes = [
            {"id": a.id, "loja_id": a.loja_id, "loja": a.loja.nome, "tipo": a.tipo, "titulo": a.titulo, "detalhe": a.detalhe,
             "origem": a.origem, "autor": a.autor.nome if a.autor else None, "criado_em": a.criado_em.isoformat()}
            for a in db.scalars(base.options(selectinload(Aviso.loja), selectinload(Aviso.autor)).order_by(Aviso.criado_em.desc(), Aviso.id.desc()).limit(4))
        ]

    conexao = {"pendente": 0, "convidada": 0, "conectada": 0}
    for l in lojas:
        conexao[l.status_conexao] = conexao.get(l.status_conexao, 0) + 1

    por_gestor = []
    if u.papel == "admin":
        grupos: dict[str, dict] = {}
        for f in itens:
            g = grupos.setdefault(f["gestor"] or "Sem gestor", {"critico": 0, "atencao": 0, "em_atendimento": 0})
            g[f["nivel"]] += 1
            g["em_atendimento"] += 1 if f["atendimento"] else 0
        total = defaultdict(int)
        for l in lojas:
            total[l.gestor.nome if l.gestor else "Sem gestor"] += 1
        por_gestor = sorted(
            ({"gestor": g, "lojas": n, **grupos.get(g, {"critico": 0, "atencao": 0, "em_atendimento": 0})} for g, n in total.items()),
            key=lambda x: (-x["critico"], -x["atencao"], x["gestor"]),
        )

    return {
        "total_lojas": len(lojas),
        "contagem": _contagem(av),
        "em_atendimento": sum(1 for f in itens if f["atendimento"]),
        "itens": itens,
        "semana": metricas.resumo_periodo(db, ids, 7),
        "avisos": {"nao_lidos": nao_lidos, "recentes": recentes},
        "conexao": conexao,
        "por_gestor": por_gestor,
        "dados_ate": metricas.data_referencia(db).isoformat(),
    }


class AnotacaoIn(BaseModel):
    tipo: str = Field(pattern="^(assumiu|nota|concluiu)$")
    texto: str = Field("", max_length=1000)


@router.post("/lojas/{loja_id}/anotacoes", status_code=201)
def anotar(loja_id: int, dados: AnotacaoIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    l = loja_ou_404(db, u, loja_id)
    texto = dados.texto.strip()
    if dados.tipo == "nota" and not texto:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escreva a anotação antes de salvar")
    if not acompanhamento.tabela_ok():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "O acompanhamento ainda não está disponível neste banco. Avise o administrador.")
    db.add(Anotacao(loja_id=l.id, usuario_id=u.id, tipo=dados.tipo, texto=texto))
    db.commit()
    return acompanhamento.situacoes(db, [l.id]).get(l.id, {})


@router.get("/lojas/{loja_id}/historico")
def historico(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    """Linha do tempo da loja: o que a equipe anotou e o que mudou no iFood."""
    l = loja_ou_404(db, u, loja_id)
    avisos = db.scalars(
        select(Aviso).where(Aviso.loja_id == l.id).options(selectinload(Aviso.autor)).order_by(Aviso.criado_em.desc(), Aviso.id.desc()).limit(40)
    ).all()
    eventos = [{"classe": "equipe", **a} for a in acompanhamento.historico(db, l.id)]
    eventos += [
        {"classe": "mudanca", "id": a.id, "tipo": a.tipo, "titulo": a.titulo, "texto": a.detalhe, "origem": a.origem,
         "por": a.autor.nome if a.autor else None, "em": a.criado_em.isoformat()}
        for a in avisos
    ]
    eventos.sort(key=lambda e: e["em"], reverse=True)
    return eventos[:60]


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
    sit = acompanhamento.situacoes(db, [l.id]).get(l.id, {})
    return {
        "id": l.id, "nome": l.nome, "merchant_id": l.merchant_id, "uf": l.uf, "cidade": l.cidade, "segmento": l.segmento,
        "gestor": l.gestor.nome if l.gestor else None, "gestor_id": l.gestor_id, "status_conexao": l.status_conexao,
        "passos": a.passos, "fat_7d": round(a.fat_7d, 2), "media_semanal": round(a.media_12s, 2),
        "atendimento": sit.get("em_andamento"), "ultima_nota": sit.get("ultima_nota"), "concluido": sit.get("concluido"),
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
