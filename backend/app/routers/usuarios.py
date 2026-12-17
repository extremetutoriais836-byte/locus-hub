from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import PAPEIS, Loja, Usuario
from ..security import hash_senha, so_admin
from .auth import usuario_out

router = APIRouter(prefix="/api", tags=["usuarios"])


@router.get("/usuarios")
def listar(db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    contagem = dict(db.execute(select(Loja.gestor_id, func.count(Loja.id)).group_by(Loja.gestor_id)).all())
    return [{**usuario_out(x), "ativo": x.ativo, "lojas": contagem.get(x.id, 0)} for x in db.scalars(select(Usuario).order_by(Usuario.nome))]


class UsuarioIn(BaseModel):
    email: str = Field(min_length=3, max_length=160)
    nome: str = Field(min_length=1, max_length=120)
    senha: str = Field(min_length=8, max_length=128)
    papel: str
    carteira_de_id: int | None = None


def _validar(db: Session, papel: str, carteira_de_id: int | None):
    if papel not in PAPEIS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Papel inválido")
    if papel == "leitura" and carteira_de_id is not None:
        g = db.get(Usuario, carteira_de_id)
        if g is None or g.papel != "gestor":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "carteira_de_id deve ser um gestor")


@router.post("/usuarios", status_code=201)
def criar(dados: UsuarioIn, db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    _validar(db, dados.papel, dados.carteira_de_id)
    if db.scalar(select(Usuario).where(func.lower(Usuario.email) == dados.email.lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um usuário com este e-mail")
    novo = Usuario(
        email=dados.email.lower(), nome=dados.nome, senha_hash=hash_senha(dados.senha.strip()), papel=dados.papel,
        carteira_de_id=dados.carteira_de_id if dados.papel == "leitura" else None,
    )
    db.add(novo)
    db.commit()
    return usuario_out(novo)


class UsuarioPatch(BaseModel):
    nome: str | None = None
    papel: str | None = None
    ativo: bool | None = None
    senha: str | None = Field(None, min_length=8, max_length=128)
    carteira_de_id: int | None = None


@router.patch("/usuarios/{usuario_id}")
def editar(usuario_id: int, dados: UsuarioPatch, db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    alvo = db.get(Usuario, usuario_id)
    if alvo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    papel = dados.papel or alvo.papel
    _validar(db, papel, dados.carteira_de_id)
    if alvo.id == u.id and (dados.ativo is False or (dados.papel and dados.papel != "admin")):
        raise HTTPException(status.HTTP_409_CONFLICT, "Você não pode remover o próprio acesso de administrador")
    if dados.nome is not None:
        alvo.nome = dados.nome
    if dados.ativo is not None:
        alvo.ativo = dados.ativo
    if dados.senha:
        alvo.senha_hash = hash_senha(dados.senha.strip())
    alvo.papel = papel
    if "carteira_de_id" in dados.model_fields_set or papel != "leitura":
        alvo.carteira_de_id = dados.carteira_de_id if papel == "leitura" else None
    db.commit()
    return usuario_out(alvo)


class GestorIn(BaseModel):
    gestor_id: int | None


@router.patch("/lojas/{loja_id}/gestor")
def atribuir_gestor(loja_id: int, dados: GestorIn, db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    loja = db.get(Loja, loja_id)
    if loja is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loja não encontrada")
    if dados.gestor_id is not None:
        g = db.get(Usuario, dados.gestor_id)
        if g is None or g.papel != "gestor":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "gestor_id deve ser um gestor")
    loja.gestor_id = dados.gestor_id
    db.commit()
    return {"id": loja.id, "gestor_id": loja.gestor_id}
