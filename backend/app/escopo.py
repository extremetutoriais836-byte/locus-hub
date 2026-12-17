"""Isolamento de carteira.

Regra aplicada no servidor, em toda consulta: o admin enxerga a empresa inteira,
o gestor so as lojas dele, e o usuario de leitura a carteira do gestor ao qual esta
vinculado (ou nada, se nao estiver vinculado).
"""
from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import Select, false, select
from sqlalchemy.orm import Session

from .models import Aviso, Item, Loja, Usuario


def gestor_da_carteira(usuario: Usuario) -> int | None:
    if usuario.papel == "gestor":
        return usuario.id
    if usuario.papel == "leitura":
        return usuario.carteira_de_id
    return None


def escopo_lojas(usuario: Usuario) -> Select:
    """SELECT de Loja ja filtrado pela carteira do usuario."""
    q = select(Loja)
    if usuario.papel == "admin":
        return q
    gid = gestor_da_carteira(usuario)
    if gid is None:
        return q.where(false())
    return q.where(Loja.gestor_id == gid)


def ids_lojas(db: Session, usuario: Usuario) -> list[int]:
    return list(db.scalars(escopo_lojas(usuario).with_only_columns(Loja.id)))


def loja_ou_404(db: Session, usuario: Usuario, loja_id: int) -> Loja:
    """Busca loja respeitando o escopo. Loja de outra carteira responde 404, nao 403,
    para nao confirmar que o id existe."""
    loja = db.scalar(escopo_lojas(usuario).where(Loja.id == loja_id))
    if loja is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loja não encontrada")
    return loja


def item_ou_404(db: Session, usuario: Usuario, item_id: int) -> Item:
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item não encontrado")
    loja_ou_404(db, usuario, item.loja_id)
    return item


def aviso_ou_404(db: Session, usuario: Usuario, aviso_id: int) -> Aviso:
    aviso = db.get(Aviso, aviso_id)
    if aviso is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aviso não encontrado")
    loja_ou_404(db, usuario, aviso.loja_id)
    return aviso
