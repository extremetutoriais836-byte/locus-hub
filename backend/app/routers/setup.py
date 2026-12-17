"""Carga inicial do banco em producao, em etapas curtas (cabem no limite do serverless).

Habilitado so com SETUP_ENABLED=1. Exige SEED_SENHA (senha dos usuarios do seed).
1. GET /api/setup?etapa=base      -> tabelas, usuarios, lojas, cardapio e avisos (so com banco vazio)
2. GET /api/setup?etapa=metricas&lote=0..7 -> 12 meses de metricas de 20 lojas por chamada
Depois da carga, remova SETUP_ENABLED.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select

from ..db import Base, SessionLocal, engine
from ..models import Loja, MetricaDiaria, Usuario

router = APIRouter(prefix="/api", tags=["setup"])
LOJAS_POR_LOTE = 20


@router.get("/setup")
def setup(etapa: str = Query("base", pattern="^(base|metricas)$"), lote: int = Query(0, ge=0, le=100)):
    if os.getenv("SETUP_ENABLED") != "1":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    if not os.getenv("SEED_SENHA"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Defina SEED_SENHA antes da carga")
    from seed import popular, popular_metricas  # noqa: PLC0415

    if etapa == "base":
        Base.metadata.create_all(engine)
        db = SessionLocal()
        try:
            if db.scalar(select(Usuario.id).limit(1)) is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, "Banco ja possui dados; carga recusada")
        finally:
            db.close()
        return {"ok": True, "resumo": popular(recriar=False, com_metricas=False)}

    db = SessionLocal()
    try:
        lojas = list(db.scalars(select(Loja).order_by(Loja.id).offset(lote * LOJAS_POR_LOTE).limit(LOJAS_POR_LOTE)))
        if not lojas:
            return {"ok": True, "lote": lote, "lojas": 0, "fim": True}
        n = popular_metricas(db, lojas)
        db.commit()
        total = db.scalar(select(func.count(MetricaDiaria.id)))
        return {"ok": True, "lote": lote, "lojas": len(lojas), "metricas": n, "total_metricas": total}
    finally:
        db.close()
