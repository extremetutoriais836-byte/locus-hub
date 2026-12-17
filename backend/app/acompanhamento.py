"""Acompanhamento das lojas pela equipe: assumir, anotar e concluir.

A fila de trabalho so vira fila de verdade quando da para saber quem ja esta cuidando
de cada loja. O registro e um historico; a situacao atual e o ultimo assumiu/concluiu.
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .db import engine
from .models import Anotacao

log = logging.getLogger("locus_hub")
_tabela = {"ok": None}


def tabela_ok() -> bool:
    """Cria a tabela na primeira vez (bancos criados antes desta versao nao a tem).

    Se o banco recusar, o painel segue funcionando sem acompanhamento.
    """
    if _tabela["ok"] is None:
        try:
            Anotacao.__table__.create(engine, checkfirst=True)
            _tabela["ok"] = True
        except Exception:
            log.exception("nao foi possivel criar a tabela de anotacoes")
            _tabela["ok"] = False
    return _tabela["ok"]


def _saida(a: Anotacao) -> dict:
    return {"id": a.id, "tipo": a.tipo, "texto": a.texto, "por": a.usuario.nome, "por_id": a.usuario_id, "em": a.criado_em.isoformat()}


def situacoes(db: Session, loja_ids: list[int]) -> dict[int, dict]:
    """Por loja: {"em_andamento": {...} | None, "ultima_nota": {...} | None, "concluido": {...} | None}."""
    if not loja_ids or not tabela_ok():
        return {}
    try:
        linhas = db.scalars(
            select(Anotacao).where(Anotacao.loja_id.in_(loja_ids)).options(selectinload(Anotacao.usuario))
            .order_by(Anotacao.criado_em, Anotacao.id)
        ).all()
    except Exception:
        db.rollback()
        log.exception("falha ao ler anotacoes")
        return {}
    saida: dict[int, dict] = {}
    for a in linhas:
        s = saida.setdefault(a.loja_id, {"em_andamento": None, "ultima_nota": None, "concluido": None})
        if a.tipo == "assumiu":
            s["em_andamento"], s["ultima_nota"] = _saida(a), (_saida(a) if a.texto else None)
        elif a.tipo == "concluiu":
            s["em_andamento"], s["concluido"] = None, _saida(a)
            if a.texto:
                s["ultima_nota"] = _saida(a)
        elif a.texto:
            s["ultima_nota"] = _saida(a)
    return saida


def historico(db: Session, loja_id: int, limite: int = 50) -> list[dict]:
    if not tabela_ok():
        return []
    linhas = db.scalars(
        select(Anotacao).where(Anotacao.loja_id == loja_id).options(selectinload(Anotacao.usuario))
        .order_by(Anotacao.criado_em.desc(), Anotacao.id.desc()).limit(limite)
    ).all()
    return [_saida(a) for a in linhas]
