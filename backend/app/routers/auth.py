from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Usuario
from ..security import criar_token, qualquer_papel, verificar_senha

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    senha: str


def usuario_out(u: Usuario) -> dict:
    return {"id": u.id, "nome": u.nome, "email": u.email, "papel": u.papel, "carteira_de_id": u.carteira_de_id}


@router.post("/login")
def login(dados: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(Usuario).where(func.lower(Usuario.email) == dados.email.strip().lower()))
    if u is None or not u.ativo or not verificar_senha(dados.senha.strip(), u.senha_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha incorretos")
    return {"token": criar_token(u), "usuario": usuario_out(u)}


@router.get("/me")
def me(u: Usuario = Depends(qualquer_papel)):
    return usuario_out(u)
