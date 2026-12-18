"""Vendas no iFood (modulo Analytics/BI) e conferencia da homologacao do BI."""
from __future__ import annotations

import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..escopo import loja_ou_404
from ..ifood import analytics
from ..ifood.client import ErroIfood
from ..models import Loja, Usuario, agora
from ..sync import sincronizar_loja
from ..security import qualquer_papel, so_admin

router = APIRouter(prefix="/api", tags=["vendas"])

UUID = re.compile(r"^[0-9a-fA-F-]{8,64}$")


def _periodo(inicio: date | None, fim: date | None) -> tuple[date, date]:
    ontem = date.today() - timedelta(days=1)
    fim = fim or ontem
    inicio = inicio or (fim - timedelta(days=6))
    try:
        analytics.validar_periodo(inicio, fim)
    except analytics.ErroVendas as e:
        raise HTTPException(400, str(e))
    return inicio, fim


def _erro(e: analytics.ErroVendas):
    codigo = 400 if e.status == 400 else 403 if e.status == 403 else 503 if e.status == 503 else 502
    raise HTTPException(codigo, str(e))


@router.get("/lojas/{loja_id}/vendas")
def vendas_loja(
    loja_id: int,
    inicio: date | None = Query(None),
    fim: date | None = Query(None),
    db: Session = Depends(get_db),
    u: Usuario = Depends(qualquer_papel),
):
    loja = loja_ou_404(db, u, loja_id)
    ini, f = _periodo(inicio, fim)
    try:
        r = analytics.resumo(analytics.provider_vendas(), loja.merchant_id, ini, f)
    except analytics.ErroVendas as e:
        _erro(e)
    r["loja"] = {"id": loja.id, "nome": loja.nome}
    r["demonstracao"] = settings.vendas_provider != "ifood"
    return r


@router.get("/homologacao/token")
def homologacao_token(u: Usuario = Depends(so_admin)):
    """Diagnostico: o que o token de cada app do iFood libera (escopos e lojas)."""
    return analytics.diagnostico_token()


@router.get("/homologacao/bi")
def homologacao_bi(
    merchant_id: str = Query("", description="merchantId da loja de teste"),
    inicio: date | None = Query(None),
    fim: date | None = Query(None),
    size: int = Query(20, ge=1, le=10000),
    u: Usuario = Depends(so_admin),
):
    mid = (merchant_id or settings.ifood_loja_teste).strip()
    if not mid:
        raise HTTPException(400, "Informe o código da loja de teste do iFood (merchant ID).")
    if not UUID.match(mid):
        raise HTTPException(400, "O código da loja deve ser o merchant ID do iFood (letras, números e hífens).")
    ini, f = _periodo(inicio, fim)
    p = analytics.provider_vendas()
    try:
        conf = analytics.conferencia_homologacao(p, mid, ini, f, size=size)
        painel = analytics.resumo(p, mid, ini, f)
    except analytics.ErroVendas as e:
        _erro(e)
    return {
        "conferencia": conf,
        "painel": {**painel, "loja": {"id": None, "nome": "Loja de teste do iFood"}, "demonstracao": settings.vendas_provider != "ifood"},
        "config": {
            "provider": settings.vendas_provider,
            "modo_homologacao": settings.ifood_bi_homologacao,
            "app_bi_configurado": bool(settings.ifood_bi_client_id or settings.ifood_client_id),
            "loja_teste_padrao": settings.ifood_loja_teste,
        },
    }


class LojaTesteIn(BaseModel):
    merchant_id: str = Field(min_length=8, max_length=64)
    nome: str = Field("Loja de teste iFood", min_length=1, max_length=120)


@router.post("/homologacao/loja-teste")
def loja_teste(dados: LojaTesteIn, db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    """Coloca a loja de teste do iFood no painel (conectada) e puxa o cardapio dela."""
    mid = dados.merchant_id.strip()
    if not UUID.match(mid):
        raise HTTPException(400, "O código da loja deve ser o merchant ID do iFood (letras, números e hífens).")
    loja = db.scalar(select(Loja).where(Loja.merchant_id == mid))
    if loja is None:
        loja = Loja(nome=dados.nome.strip(), merchant_id=mid, uf="SP", cidade="Loja de teste", segmento="Teste iFood")
        db.add(loja)
    loja.status_conexao = "conectada"
    loja.conectada_em = loja.conectada_em or agora()
    db.commit()
    aviso = ""
    try:
        sincronizar_loja(db, loja)
        loja.sincronizada_em = agora()
        db.commit()
    except ErroIfood as e:
        db.rollback()
        aviso = e.amigavel
    return {"loja_id": loja.id, "nome": loja.nome, "aviso": aviso}
