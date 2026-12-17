"""Pedidos do lojista pelo WhatsApp: webhook, fila de aprovacao e configuracao."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..db import get_db
from ..escopo import escopo_lojas, loja_ou_404
from ..models import ContatoWhatsapp, GrupoWhatsapp, Loja, Solicitacao, Usuario
from ..security import qualquer_papel, quem_edita, so_admin
from ..whatsapp import aprovacoes as ap

router = APIRouter(prefix="/api", tags=["whatsapp"])


def _tabelas():
    if not ap.tabelas_ok():
        raise HTTPException(503, "As tabelas de pedidos do WhatsApp ainda não existem no banco")


@router.post("/whatsapp/webhook", include_in_schema=False)
async def webhook(request: Request, token: str = "", db: Session = Depends(get_db)):
    esperado = settings.whatsapp_webhook_token
    if settings.is_prod and not esperado:
        raise HTTPException(503, "WHATSAPP_WEBHOOK_TOKEN não configurado")
    if esperado and not hmac.compare_digest(token, esperado):
        raise HTTPException(401, "Token inválido")
    try:
        p = await request.json()
    except Exception:
        raise HTTPException(400, "JSON inválido")
    if not isinstance(p, dict):
        raise HTTPException(400, "JSON inválido")
    return ap.receber_webhook(db, p)


def _out(s: Solicitacao) -> dict:
    return {
        "id": s.id, "loja_id": s.loja_id, "loja": s.loja.nome, "autor": s.autor_nome or "Lojista", "texto": s.texto,
        "acoes": [{**a, "descricao": ap.descrever(a)} for a in (s.acoes or [])], "estado": s.estado,
        "duvida": s.resultado if s.estado == "pendente" else "", "resultado": s.resultado if s.estado != "pendente" else "",
        "motivo": s.motivo, "decidido_por": s.decidido_por.nome if s.decidido_por else None,
        "decidido_em": s.decidido_em.isoformat() if s.decidido_em else None, "criado_em": s.criado_em.isoformat(),
        "mensagens": s.mensagens or [], "pelo_grupo": bool(s.grupo_id),
    }


def _base(u: Usuario):
    sub = escopo_lojas(u).with_only_columns(Loja.id).scalar_subquery()
    return select(Solicitacao).where(Solicitacao.loja_id.in_(sub))


@router.get("/pedidos")
def listar(estado: str = Query("pendente", pattern="^(pendente|decididos|todos)$"), loja_id: int | None = None,
           db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    if not ap.tabelas_ok():
        return {"itens": [], "pendentes": 0, "provider": settings.whatsapp_provider}
    q = _base(u).options(selectinload(Solicitacao.loja), selectinload(Solicitacao.decidido_por))
    if estado == "pendente":
        q = q.where(Solicitacao.estado == "pendente")
    elif estado == "decididos":
        q = q.where(Solicitacao.estado != "pendente")
    if loja_id:
        q = q.where(Solicitacao.loja_id == loja_id)
    itens = db.scalars(q.order_by(Solicitacao.criado_em.desc(), Solicitacao.id.desc()).limit(200)).all()
    pend = db.scalar(_base(u).where(Solicitacao.estado == "pendente").with_only_columns(func.count(Solicitacao.id)))
    return {"itens": [_out(s) for s in itens], "pendentes": pend or 0, "provider": settings.whatsapp_provider}


def _sol(db: Session, u: Usuario, sid: int) -> Solicitacao:
    _tabelas()
    s = db.scalar(_base(u).where(Solicitacao.id == sid))
    if s is None:
        raise HTTPException(404, "Pedido não encontrado")
    return s


class Acao(BaseModel):
    tipo: str
    item_id: int
    depois: str | float


class AprovarIn(BaseModel):
    acoes: list[Acao] | None = Field(None, max_length=500)


class RecusarIn(BaseModel):
    motivo: str = Field("", max_length=500)


@router.post("/pedidos/{sid}/aprovar")
def aprovar(sid: int, dados: AprovarIn | None = None, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    s = _sol(db, u, sid)
    acoes = [a.model_dump() for a in dados.acoes] if dados and dados.acoes is not None else None
    s = ap.decidir(db, s, u, True, acoes=acoes)
    return _out(s)


@router.post("/pedidos/{sid}/recusar")
def recusar(sid: int, dados: RecusarIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    s = ap.decidir(db, _sol(db, u, sid), u, False, motivo=dados.motivo.strip())
    return _out(s)


class SimularIn(BaseModel):
    loja_id: int
    texto: str = Field(min_length=1, max_length=2000)
    autor: str = Field("Lojista (teste)", max_length=120)


@router.post("/pedidos/simular")
def simular(dados: SimularIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    """Testa o fluxo sem WhatsApp: como se o lojista tivesse escrito no grupo."""
    _tabelas()
    loja = loja_ou_404(db, u, dados.loja_id)
    grupo = db.scalar(select(GrupoWhatsapp).where(GrupoWhatsapp.loja_id == loja.id))
    s = ap.registrar_pedido(db, loja, dados.texto.strip(), dados.autor.strip(), "", grupo.grupo_id if grupo else f"teste-loja-{loja.id}")
    if s is None:
        return {"criado": False, "mensagem": "Essa mensagem não parece um pedido de mudança no cardápio (pausar, reativar, preço ou nome). No grupo ela seria ignorada."}
    db.refresh(s)
    return {"criado": True, "pedido": _out(s)}


# ---------- configuracao ----------

class NumeroIn(BaseModel):
    telefone: str = Field("", max_length=30)


@router.get("/whatsapp/meu-numero")
def meu_numero(db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    if not ap.tabelas_ok():
        return {"telefone": ""}
    c = db.scalar(select(ContatoWhatsapp).where(ContatoWhatsapp.usuario_id == u.id))
    return {"telefone": c.telefone if c else ""}


@router.put("/whatsapp/meu-numero")
def salvar_numero(dados: NumeroIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    _tabelas()
    tel = ap.so_digitos(dados.telefone)
    if tel and len(tel) in (10, 11):
        tel = "55" + tel
    if tel and not 12 <= len(tel) <= 13:
        raise HTTPException(422, "Número inválido. Use DDD + número, por exemplo (82) 99999-0000.")
    outro = db.scalar(select(ContatoWhatsapp).where(ContatoWhatsapp.telefone == tel, ContatoWhatsapp.usuario_id != u.id)) if tel else None
    if outro:
        raise HTTPException(409, "Este número já está cadastrado para outra pessoa da equipe.")
    c = db.scalar(select(ContatoWhatsapp).where(ContatoWhatsapp.usuario_id == u.id))
    if not tel:
        if c:
            db.delete(c)
    elif c:
        c.telefone = tel
    else:
        db.add(ContatoWhatsapp(usuario_id=u.id, telefone=tel))
    db.commit()
    return {"telefone": tel}


@router.get("/whatsapp/grupos")
def grupos(db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    if not ap.tabelas_ok():
        return []
    gs = db.scalars(select(GrupoWhatsapp).options(selectinload(GrupoWhatsapp.loja)).order_by(GrupoWhatsapp.loja_id.is_not(None), GrupoWhatsapp.nome)).all()
    return [{"id": g.id, "grupo_id": g.grupo_id, "nome": g.nome or g.grupo_id, "loja_id": g.loja_id, "loja": g.loja.nome if g.loja else None} for g in gs]


class GrupoIn(BaseModel):
    loja_id: int | None = None


@router.patch("/whatsapp/grupos/{gid}")
def vincular_grupo(gid: int, dados: GrupoIn, db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    _tabelas()
    g = db.get(GrupoWhatsapp, gid)
    if g is None:
        raise HTTPException(404, "Grupo não encontrado")
    if dados.loja_id is not None and db.get(Loja, dados.loja_id) is None:
        raise HTTPException(404, "Loja não encontrada")
    g.loja_id = dados.loja_id
    db.commit()
    return {"id": g.id, "loja_id": g.loja_id}
