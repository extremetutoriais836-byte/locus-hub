"""Operacao da loja no iFood: pausas (interrupcoes) e horarios de funcionamento."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..escopo import loja_ou_404
from ..ifood.client import ErroIfood, provider_catalogo
from ..ifood.merchant import DIAS_SEMANA, DadoInvalido, mensagem, provider_merchant, validar_pausa, validar_turnos
from ..config import settings
from ..models import Loja, Usuario
from ..security import qualquer_papel, quem_edita, so_admin

log = logging.getLogger("locus_hub.operacao")
router = APIRouter(prefix="/api", tags=["operacao"])


def _conectada(db: Session, u: Usuario, loja_id: int) -> Loja:
    loja = loja_ou_404(db, u, loja_id)
    if loja.status_conexao != "conectada":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta loja ainda não autorizou a Locus no iFood.")
    return loja


def _falha(db: Session, e: ErroIfood):
    db.rollback()
    log.warning("operacao iFood falhou: %s", e)
    raise HTTPException(status.HTTP_502_BAD_GATEWAY, {"erro": mensagem(e), "codigo": e.codigo})


def _turno_out(s: dict) -> dict:
    h, m = (int(x) for x in str(s.get("start", "00:00")).split(":")[:2])
    ini = h * 60 + m
    fim = (ini + int(s.get("duration") or 0)) % 1440
    return {"id": s.get("id"), "dia": s.get("dayOfWeek"), "inicio": f"{h:02d}:{m:02d}", "fim": f"{fim // 60:02d}:{fim % 60:02d}",
            "duracao": int(s.get("duration") or 0)}


def _ordenar(turnos: list[dict]) -> list[dict]:
    return sorted(turnos, key=lambda t: (DIAS_SEMANA.index(t["dia"]) if t["dia"] in DIAS_SEMANA else 9, t["inicio"]))


@router.get("/lojas/{loja_id}/operacao")
def operacao(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    loja = _conectada(db, u, loja_id)
    try:
        pausas = provider_merchant(db).listar_pausas(loja.merchant_id)
        horarios = provider_merchant(db).ler_horarios(loja.merchant_id)
        st = provider_catalogo(db).status_loja(loja.merchant_id)
    except ErroIfood as e:
        _falha(db, e)
    db.commit()
    return {
        "status": st.estado if st else loja.status_operacao,
        "status_detalhe": st.detalhe if st else "",
        "pausas": sorted(({"id": p.get("id"), "motivo": p.get("description", ""), "inicio": p.get("start"), "fim": p.get("end")} for p in pausas),
                         key=lambda p: p["inicio"] or ""),
        "horarios": _ordenar([_turno_out(s) for s in horarios]),
    }


class PausaIn(BaseModel):
    motivo: str = Field(min_length=1, max_length=255)
    minutos: int = Field(ge=1, le=7 * 24 * 60)
    inicio: datetime | None = None  # vazio = agora


@router.post("/lojas/{loja_id}/pausas", status_code=201)
def criar_pausa(loja_id: int, dados: PausaIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    loja = _conectada(db, u, loja_id)
    agora = datetime.now(timezone.utc).replace(microsecond=0)
    inicio = dados.inicio or agora
    if inicio.tzinfo is None:
        inicio = inicio.replace(tzinfo=timezone.utc)
    fim = inicio + timedelta(minutes=dados.minutos)
    try:
        validar_pausa(dados.motivo.strip(), inicio, fim)
    except DadoInvalido as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    try:
        p = provider_merchant(db).criar_pausa(loja.merchant_id, dados.motivo.strip(), inicio, fim)
    except ErroIfood as e:
        _falha(db, e)
    if inicio <= agora:
        loja.status_operacao = "pausa"
    db.commit()
    log.info("pausa criada loja=%s por=%s ate=%s", loja.id, u.id, fim.isoformat())
    return {"id": p.get("id"), "motivo": p.get("description"), "inicio": p.get("start"), "fim": p.get("end")}


@router.delete("/lojas/{loja_id}/pausas/{pausa_id}", status_code=204)
def remover_pausa(loja_id: int, pausa_id: str, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    loja = _conectada(db, u, loja_id)
    try:
        provider_merchant(db).remover_pausa(loja.merchant_id, pausa_id)
    except ErroIfood as e:
        _falha(db, e)
    if loja.status_operacao == "pausa":
        loja.status_operacao = "aberta"
    db.commit()
    return Response(status_code=204)


class TurnoIn(BaseModel):
    dia: str
    inicio: str = Field(pattern=r"^\d{2}:\d{2}$")
    fim: str = Field(pattern=r"^\d{2}:\d{2}$")


class HorariosIn(BaseModel):
    turnos: list[TurnoIn] = Field(max_length=70)


def _para_ifood(t: TurnoIn) -> dict:
    hi, mi = (int(x) for x in t.inicio.split(":"))
    hf, mf = (int(x) for x in t.fim.split(":"))
    if hi > 23 or mi > 59 or hf > 24 or mf > 59 or (hf == 24 and mf):
        raise DadoInvalido(f"Horário inválido: {t.inicio} às {t.fim}.")
    ini, fim = hi * 60 + mi, hf * 60 + mf
    if fim == ini:
        raise DadoInvalido(f"O turno de {t.inicio} às {t.fim} não tem duração.")
    dur = fim - ini if fim > ini else 1440 - ini + fim  # fim menor que o inicio = passa da meia-noite
    return {"dayOfWeek": t.dia, "start": f"{t.inicio}:00", "duration": dur}


@router.put("/lojas/{loja_id}/horarios")
def salvar_horarios(loja_id: int, dados: HorariosIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    loja = _conectada(db, u, loja_id)
    try:
        turnos = [_para_ifood(t) for t in dados.turnos]
        validar_turnos(turnos)
    except DadoInvalido as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e))
    try:
        salvos = provider_merchant(db).salvar_horarios(loja.merchant_id, turnos)
    except ErroIfood as e:
        _falha(db, e)
    db.commit()
    log.info("horarios salvos loja=%s por=%s turnos=%s", loja.id, u.id, len(turnos))
    return {"horarios": _ordenar([_turno_out(s) for s in salvos])}


@router.get("/homologacao/lojas-ifood")
def lojas_ifood(db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    """GET /merchants: lojas que autorizaram o app no iFood (para conferir na homologacao)."""
    try:
        lojas = provider_merchant(db).listar_lojas()
    except ErroIfood as e:
        _falha(db, e)
    return [{"id": l.get("id"), "nome": l.get("name"), "razao_social": l.get("corporateName")} for l in lojas]


OPERACOES = {"DELIVERY": "Entrega", "TAKEOUT": "Retirada", "INDOOR": "Consumo no local"}
CANAIS = {"MARKETPLACE": "App do iFood", "WHATSAPP": "WhatsApp", "DIGITAL_CATALOG": "Cardápio digital", "TOTEM": "Totem"}


@router.get("/lojas/{loja_id}/ifood-detalhe")
def detalhe_ifood(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    """GET /merchants/{id}: dados completos da loja como o iFood tem."""
    loja = _conectada(db, u, loja_id)
    try:
        d = provider_merchant(db).detalhe_loja(loja.merchant_id)
    except ErroIfood as e:
        _falha(db, e)
    end = d.get("address") or {}
    linha_end = ", ".join(x for x in [" ".join(x for x in [end.get("street"), end.get("number")] if x), end.get("district"),
                                      " / ".join(x for x in [end.get("city"), end.get("state")] if x), end.get("postalCode")] if x)
    return {
        "id": d.get("id"), "nome": d.get("name"), "razao_social": d.get("corporateName"), "descricao": d.get("description") or "",
        "tipo": d.get("type"), "situacao": d.get("status"), "ticket_medio": d.get("averageTicket"), "criada_em": d.get("createdAt"),
        "endereco": linha_end,
        "operacoes": [{"nome": OPERACOES.get(o.get("name"), o.get("name")),
                       "canais": [CANAIS.get(c.get("name"), c.get("name")) for c in o.get("salesChannels") or [] if c.get("enabled")]}
                      for o in d.get("operations") or []],
    }


@router.get("/homologacao/app")
def app_homologacao(u: Usuario = Depends(so_admin)):
    """client_id do app de teste em uso (o iFood pede que apareca nos videos). Nunca devolve o segredo."""
    return {"client_id": settings.ifood_client_id.strip(), "catalogo": settings.catalog_provider}
