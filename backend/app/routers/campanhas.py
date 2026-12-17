"""Campanhas com produto isca: o gestor pede em linguagem livre e o painel executa."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..campanhas import servico as sv
from ..config import settings
from ..db import get_db
from ..escopo import escopo_lojas
from ..ifood.client import MockCatalogo, provider_catalogo
from ..models import Campanha, CampanhaItem, Loja, Usuario
from ..security import qualquer_papel, quem_edita

router = APIRouter(prefix="/api", tags=["campanhas"])


def _out(c: Campanha) -> dict:
    return {
        "id": c.id, "nome": c.nome, "texto": c.pedido_texto, "origem": c.origem, "estado": c.estado,
        "criado_por": c.criado_por.nome if c.criado_por else None, "criada_em": c.criada_em.isoformat(),
        "encerrada_em": c.encerrada_em.isoformat() if c.encerrada_em else None,
        "itens": [{
            "id": ci.id, "loja_id": ci.loja_id, "loja": ci.loja.nome, "item_id": ci.item_id, "item": ci.item_nome,
            "limite": ci.limite, "restante": ci.restante, "vendidas": ci.limite - (ci.restante if ci.restante is not None else ci.limite),
            "estado": ci.estado, "erro": ci.erro, "pausado_em": ci.pausado_em.isoformat() if ci.pausado_em else None,
            "lido_em": ci.lido_em.isoformat() if ci.lido_em else None,
        } for ci in c.itens],
    }


def _base(u: Usuario):
    sub = escopo_lojas(u).with_only_columns(Loja.id).scalar_subquery()
    return select(Campanha).where(Campanha.id.in_(select(CampanhaItem.campanha_id).where(CampanhaItem.loja_id.in_(sub))))


def _campanha(db: Session, u: Usuario, cid: int) -> Campanha:
    sv.exigir_tabelas()
    c = db.scalar(_base(u).where(Campanha.id == cid))
    if c is None:
        raise HTTPException(404, "Campanha não encontrada")
    return c


@router.get("/campanhas")
def listar(estado: str = Query("ativa", pattern="^(ativa|encerrada|todas)$"), db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    if not sv.tabelas_ok():
        return {"itens": [], "ativas": 0, "demonstracao": settings.catalog_provider != "ifood"}
    q = _base(u).options(selectinload(Campanha.itens).selectinload(CampanhaItem.loja), selectinload(Campanha.criado_por))
    if estado != "todas":
        q = q.where(Campanha.estado == estado)
    cs = db.scalars(q.order_by(Campanha.id.desc()).limit(100)).all()
    ativas = len(db.scalars(_base(u).where(Campanha.estado == "ativa")).all())
    return {"itens": [_out(c) for c in cs], "ativas": ativas, "demonstracao": settings.catalog_provider != "ifood"}


class PedidoIn(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


@router.post("/campanhas/entender")
def entender(dados: PedidoIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    """Mostra o que o agente entendeu, sem executar."""
    p = sv.entender_pedido(db, u, dados.texto)
    return {"tipo": p.tipo, "acoes": p.acoes, "duvida": p.duvida, "campanha_id": p.campanha_id, "reativar": p.reativar,
            "lojas": [l.nome for l in p.lojas]}


@router.post("/campanhas/pedir")
def pedir(dados: PedidoIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    """O gestor escreve o que quer; o agente entende e executa."""
    return sv.executar(db, u, dados.texto.strip(), origem="painel")


class AcaoIn(BaseModel):
    item_id: int
    limite: int = Field(ge=1, le=99999)


class CriarIn(BaseModel):
    acoes: list[AcaoIn] = Field(min_length=1, max_length=200)
    texto: str = Field("", max_length=2000)


@router.post("/campanhas")
def criar(dados: CriarIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    """Executa o que foi entendido, depois de o gestor ajustar na tela."""
    c = sv.criar(db, u, [a.model_dump() for a in dados.acoes], texto=dados.texto, origem="painel")
    return _out(c)


@router.post("/campanhas/{cid}/atualizar")
def atualizar(cid: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    c = _campanha(db, u, cid)
    sv.atualizar(db, [ci for ci in c.itens if ci.estado == "vendendo"])
    db.refresh(c)
    return _out(c)


class EncerrarIn(BaseModel):
    reativar: bool = False


@router.post("/campanhas/{cid}/encerrar")
def encerrar(cid: int, dados: EncerrarIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    c = sv.encerrar(db, u, _campanha(db, u, cid), reativar=dados.reativar)
    return _out(c)


class VendaIn(BaseModel):
    quantidade: int = Field(1, ge=1, le=1000)


@router.post("/campanhas/itens/{ciid}/simular-venda")
def simular_venda(ciid: int, dados: VendaIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    """Só na demonstração: finge que clientes compraram a isca, para ver a pausa acontecer."""
    provider = provider_catalogo(db)
    if not isinstance(provider, MockCatalogo):
        raise HTTPException(409, "Só existe no modo de demonstração")
    sv.exigir_tabelas()
    ci = db.get(CampanhaItem, ciid)
    if ci is None or ci.estado != "vendendo":
        raise HTTPException(404, "Item da campanha não está vendendo")
    c = _campanha(db, u, ci.campanha_id)
    provider.simular_venda(db.get(Loja, ci.loja_id).merchant_id, ci.product_id, dados.quantidade)
    db.commit()
    sv.atualizar(db, [ci], provider)
    db.refresh(c)
    return _out(c)


@router.post("/cron/campanhas")
def cron(authorization: str = Header(""), db: Session = Depends(get_db)):
    """Agendador: le o estoque das iscas ativas e pausa/avisa as que zeraram."""
    if not settings.cron_secret or not hmac.compare_digest(authorization, f"Bearer {settings.cron_secret}"):
        raise HTTPException(401, "Segredo do cron invalido")
    if not sv.tabelas_ok():
        return {"itens": 0, "esgotados": 0}
    itens = sv.itens_ativos(db)
    return {"itens": len(itens), "esgotados": sv.atualizar(db, itens)}
