from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..escopo import aviso_ou_404, escopo_lojas
from ..models import Aviso, AvisoLido, Loja, Usuario
from ..security import qualquer_papel

router = APIRouter(prefix="/api/avisos", tags=["avisos"])


def _base(u: Usuario):
    sub = escopo_lojas(u).with_only_columns(Loja.id).scalar_subquery()
    return select(Aviso).where(Aviso.loja_id.in_(sub))


@router.get("")
def listar(
    so_nao_lidos: bool = False,
    origem: str | None = Query(None, pattern="^(LOCUS|EXTERNO)$"),
    loja_id: int | None = None,
    limite: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    u: Usuario = Depends(qualquer_papel),
):
    lidos = select(AvisoLido.aviso_id).where(AvisoLido.usuario_id == u.id)
    q = _base(u).options(selectinload(Aviso.loja), selectinload(Aviso.autor))
    if so_nao_lidos:
        q = q.where(Aviso.id.not_in(lidos))
    if origem:
        q = q.where(Aviso.origem == origem)
    if loja_id:
        q = q.where(Aviso.loja_id == loja_id)
    avisos = db.scalars(q.order_by(Aviso.criado_em.desc(), Aviso.id.desc()).limit(limite)).all()
    ids_lidos = set(db.scalars(lidos))
    nao_lidos = db.scalar(_base(u).where(Aviso.id.not_in(lidos)).with_only_columns(func.count(Aviso.id)))
    return {
        "nao_lidos": nao_lidos,
        "itens": [
            {
                "id": a.id, "loja_id": a.loja_id, "loja": a.loja.nome, "tipo": a.tipo, "titulo": a.titulo, "detalhe": a.detalhe,
                "origem": a.origem, "autor": a.autor.nome if a.autor else None, "criado_em": a.criado_em.isoformat(),
                "lido": a.id in ids_lidos,
            }
            for a in avisos
        ],
    }


def _marcar(db: Session, u: Usuario, ids: list[int]) -> int:
    ja = set(db.scalars(select(AvisoLido.aviso_id).where(AvisoLido.usuario_id == u.id, AvisoLido.aviso_id.in_(ids))))
    n = 0
    for i in ids:
        if i not in ja:
            db.add(AvisoLido(aviso_id=i, usuario_id=u.id))
            n += 1
    db.commit()
    return n


@router.post("/{aviso_id}/lido")
def marcar_lido(aviso_id: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    aviso_ou_404(db, u, aviso_id)
    return {"marcados": _marcar(db, u, [aviso_id])}


class LidosIn(BaseModel):
    ids: list[int] | None = Field(None, max_length=1000)


@router.post("/lidos")
def marcar_todos(dados: LidosIn, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    q = _base(u).with_only_columns(Aviso.id)
    if dados.ids:
        q = q.where(Aviso.id.in_(dados.ids))
    return {"marcados": _marcar(db, u, list(db.scalars(q)))}
