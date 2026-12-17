from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..escopo import loja_ou_404
from ..ifood.client import ErroIfood
from ..models import SyncExecucao, Usuario
from ..security import qualquer_papel, quem_edita, so_admin
from ..sync import sincronizar_loja, sincronizar_lote

router = APIRouter(prefix="/api", tags=["sync"])


def _exec_out(e: SyncExecucao) -> dict:
    return {
        "id": e.id, "origem": e.origem, "lojas": e.lojas, "avisos_gerados": e.avisos_gerados, "erros": e.erros,
        "iniciado_em": e.iniciado_em.isoformat(), "terminado_em": e.terminado_em.isoformat() if e.terminado_em else None,
    }


@router.post("/cron/sync")
def cron_sync(
    lote: int = Query(40, ge=1, le=200),
    authorization: str = Header(""),
    db: Session = Depends(get_db),
):
    """Modo serverless: chamado por agendador externo com Authorization: Bearer <CRON_SECRET>."""
    esperado = f"Bearer {settings.cron_secret}"
    if not settings.cron_secret or not hmac.compare_digest(authorization, esperado):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Segredo do cron invalido")
    return _exec_out(sincronizar_lote(db, "cron", lote))


@router.post("/sync")
def sync_manual(lote: int = Query(40, ge=1, le=200), db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    return _exec_out(sincronizar_lote(db, "manual", lote))


@router.post("/lojas/{loja_id}/sync")
def sync_loja(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    loja = loja_ou_404(db, u, loja_id)
    if loja.status_conexao != "conectada":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta loja ainda não está conectada ao iFood")
    try:
        n = sincronizar_loja(db, loja)
    except ErroIfood as e:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))
    db.commit()
    return {"avisos_gerados": n}


@router.get("/sync/execucoes")
def execucoes(db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    es = db.scalars(select(SyncExecucao).order_by(SyncExecucao.id.desc()).limit(20)).all()
    return [_exec_out(e) for e in es]
