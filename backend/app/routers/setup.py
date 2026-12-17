"""Carga inicial do banco em producao.

Habilitado so com SETUP_ENABLED=1 e so funciona com o banco VAZIO (sem usuarios).
Depois da carga, desligue a variavel. Exige SEED_SENHA (senha dos usuarios do seed).
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import inspect, select

from ..db import Base, SessionLocal, engine
from ..models import Usuario

router = APIRouter(prefix="/api", tags=["setup"])


@router.get("/setup")
def setup():
    if os.getenv("SETUP_ENABLED") != "1":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    if not os.getenv("SEED_SENHA"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Defina SEED_SENHA antes da carga")
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if db.scalar(select(Usuario.id).limit(1)) is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Banco ja possui dados; carga recusada")
    finally:
        db.close()
    from seed import popular  # noqa: PLC0415

    resumo = popular(recriar=False)
    return {"ok": True, "resumo": resumo, "tabelas": len(inspect(engine).get_table_names(schema=Base.metadata.schema))}
