from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Usuario
from ..security import criar_token, hash_senha, qualquer_papel, verificar_senha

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
def me(db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    carteira = db.get(Usuario, u.carteira_de_id).nome if u.carteira_de_id else None
    # demonstracao: enquanto a homologacao do iFood nao sai, os numeros sao ficticios e a tela avisa.
    return {**usuario_out(u), "carteira_de": carteira, "demonstracao": settings.metrics_provider == "mock"}


class SenhaIn(BaseModel):
    atual: str
    nova: str = Field(min_length=8, max_length=128)


@router.post("/senha")
def trocar_senha(dados: SenhaIn, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    if not verificar_senha(dados.atual.strip(), u.senha_hash):
        raise HTTPException(status.HTTP_409_CONFLICT, "A senha atual não confere")
    nova = dados.nova.strip()
    if len(nova) < 8:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A nova senha precisa ter pelo menos 8 caracteres")
    u.senha_hash = hash_senha(nova)
    db.commit()
    return {"ok": True}
