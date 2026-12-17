"""Experiencia do cliente: indicadores, caixa de avaliacoes e respostas."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import cx
from ..db import get_db
from ..escopo import escopo_lojas, loja_ou_404
from ..models import AvaliacaoCliente, Loja, Usuario, agora
from ..security import qualquer_papel, quem_edita, so_admin

router = APIRouter(prefix="/api/cx", tags=["cx"])


def _lojas(db: Session, u: Usuario) -> list[Loja]:
    return list(db.scalars(escopo_lojas(u).options(selectinload(Loja.gestor)).order_by(Loja.nome)))


@router.get("")
def resumo(
    dias: int = Query(30, ge=7, le=90), loja_id: int | None = None,
    db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel),
):
    lojas = _lojas(db, u)
    if loja_id is not None:
        loja_ou_404(db, u, loja_id)
    d = cx.resumo(db, lojas, dias, loja_id)
    d["motivos_catalogo"] = cx.ROTULOS
    return d


def _saida(a: AvaliacaoCliente) -> dict:
    return {
        "id": a.id, "loja_id": a.loja_id, "loja": a.loja.nome, "uf": a.loja.uf, "pedido": a.pedido_codigo,
        "cliente": a.cliente, "criada_em": a.criada_em.isoformat(), "nota": a.nota, "comentario": a.comentario,
        "motivos": [{"chave": m, "rotulo": cx.ROTULOS.get(m, m), "negativo": m in cx.NEGATIVOS} for m in a.motivos or []],
        "resposta": a.resposta, "respondida_em": a.respondida_em.isoformat() if a.respondida_em else None,
        "respondida_por": a.respondida_por.nome if a.respondida_por else None,
        "sugestao": None if a.respondida_em or not a.comentario else cx.sugestao_resposta(a),
    }


@router.get("/avaliacoes")
def avaliacoes(
    loja_id: int | None = None,
    nota: str | None = Query(None, pattern="^(negativas|positivas|[1-5])$"),
    situacao: str | None = Query(None, pattern="^(sem_resposta|respondidas|com_comentario)$"),
    motivo: str | None = None,
    limite: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0),
    db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel),
):
    q = select(AvaliacaoCliente).where(AvaliacaoCliente.loja_id.in_(escopo_lojas(u).with_only_columns(Loja.id)))
    if loja_id is not None:
        loja_ou_404(db, u, loja_id)
        q = q.where(AvaliacaoCliente.loja_id == loja_id)
    if nota == "negativas":
        q = q.where(AvaliacaoCliente.nota <= 3)
    elif nota == "positivas":
        q = q.where(AvaliacaoCliente.nota >= 4)
    elif nota:
        q = q.where(AvaliacaoCliente.nota == int(nota))
    if situacao == "sem_resposta":
        q = q.where(AvaliacaoCliente.comentario != "", AvaliacaoCliente.respondida_em.is_(None))
    elif situacao == "respondidas":
        q = q.where(AvaliacaoCliente.respondida_em.is_not(None))
    elif situacao == "com_comentario":
        q = q.where(AvaliacaoCliente.comentario != "")
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(
        q.options(selectinload(AvaliacaoCliente.loja), selectinload(AvaliacaoCliente.respondida_por))
        .order_by(AvaliacaoCliente.criada_em.desc()).limit(500 if motivo else limite).offset(0 if motivo else offset)
    ).all()
    if motivo:  # JSON nao filtra igual em SQLite e Postgres; filtra aqui sobre as mais recentes
        rows = [r for r in rows if motivo in (r.motivos or [])]
        total = len(rows)
        rows = rows[offset:offset + limite]
    return {"total": total, "itens": [_saida(a) for a in rows]}


class RespostaIn(BaseModel):
    texto: str = Field(min_length=3, max_length=1000)


@router.post("/avaliacoes/{avaliacao_id}/resposta")
def responder(avaliacao_id: int, dados: RespostaIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    a = db.get(AvaliacaoCliente, avaliacao_id)
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Avaliacao nao encontrada")
    loja_ou_404(db, u, a.loja_id)
    if a.respondida_em:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta avaliacao ja foi respondida")
    a.resposta = dados.texto.strip()
    a.respondida_em = agora()
    a.respondida_por_id = u.id
    db.commit()
    db.refresh(a)
    return _saida(a)


@router.post("/demo")
def demo(db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    """Carrega avaliacoes de demonstracao enquanto a API de Avaliacoes do iFood nao esta homologada."""
    if db.scalar(select(AvaliacaoCliente.id).limit(1)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Ja existem avaliacoes carregadas")
    n = cx.gerar_demo(db)
    db.commit()
    return {"ok": True, "avaliacoes": n}
