"""Cardapio: leitura, edicao de item e operacoes em lote.

Fluxo de toda escrita:
1. Registra a Mutacao (estado=pendente) e faz commit ANTES de chamar o iFood.
2. Chama o iFood.
3. Sucesso: atualiza a copia local e marca ok. Falha: marca falhou e responde 502
   com os valores antigos, para a tela desfazer a mudanca otimista.
"""
from __future__ import annotations

import copy
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..escopo import item_ou_404, loja_ou_404
from ..ifood.client import ErroIfood, provider_catalogo
from ..ifood.payload import PayloadIncompleto, montar_put_item
from ..models import Categoria, Item, Loja, Mutacao, Usuario, agora
from ..security import qualquer_papel, quem_edita

router = APIRouter(prefix="/api", tags=["cardapio"])

STATUS_VALIDOS = {"AVAILABLE", "UNAVAILABLE"}
LIMITE_LOTE = 500


def item_out(i: Item) -> dict:
    raw = i.raw or {}
    grupos = raw.get("optionGroups") or []
    canais = (raw.get("item") or {}).get("contextModifiers") or []
    return {
        "id": i.id, "ifood_id": i.ifood_id, "categoria_id": i.categoria_id, "nome": i.nome, "descricao": i.descricao,
        "preco": i.preco, "status": i.status,
        "complementos": [{"nome": g.get("name"), "opcoes": len(g.get("optionIds") or [])} for g in grupos],
        "canais": [c.get("catalogContext") for c in canais],
        "atualizado_em": i.atualizado_em.isoformat() if i.atualizado_em else None,
    }


@router.get("/lojas/{loja_id}/cardapio")
def cardapio(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    loja = loja_ou_404(db, u, loja_id)
    cats = db.scalars(select(Categoria).where(Categoria.loja_id == loja.id).order_by(Categoria.ordem, Categoria.nome)).all()
    itens = db.scalars(select(Item).where(Item.loja_id == loja.id).order_by(Item.nome)).all()
    por_cat: dict[int, list] = defaultdict(list)
    for i in itens:
        por_cat[i.categoria_id].append(item_out(i))
    return {
        "loja": {"id": loja.id, "nome": loja.nome},
        "categorias": [{"id": c.id, "nome": c.nome, "itens": por_cat.get(c.id, [])} for c in cats],
        "total_itens": len(itens),
        "pausados": sum(1 for i in itens if i.status != "AVAILABLE"),
    }


class ItemPatch(BaseModel):
    nome: str | None = Field(None, min_length=1, max_length=200)
    descricao: str | None = Field(None, max_length=1000)
    preco: float | None = Field(None, gt=0, le=100000)
    status: str | None = None

    @field_validator("status")
    @classmethod
    def _st(cls, v):
        if v is not None and v not in STATUS_VALIDOS:
            raise ValueError("status deve ser AVAILABLE ou UNAVAILABLE")
        return v


def _registrar(db: Session, u: Usuario, item: Item, campo: str, antes, depois) -> Mutacao:
    m = Mutacao(
        loja_id=item.loja_id, item_id=item.id, usuario_id=u.id, campo=campo,
        antes=str(round(float(antes), 2)) if campo == "preco" else str(antes),
        depois=str(round(float(depois), 2)) if campo == "preco" else str(depois),
    )
    db.add(m)
    return m


def _falhou(db: Session, muts: list[Mutacao], erro: Exception, antes: dict | list):
    db.rollback()
    for m in muts:
        m = db.merge(m)
        m.estado, m.erro = "falhou", str(erro)[:500]
    db.commit()
    raise HTTPException(status.HTTP_502_BAD_GATEWAY, {"erro": f"O iFood recusou a alteração: {erro}", "rollback": antes})


@router.patch("/itens/{item_id}")
def editar_item(item_id: int, dados: ItemPatch, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    item = item_ou_404(db, u, item_id)
    loja = db.get(Loja, item.loja_id)
    alteracoes = {k: v for k, v in dados.model_dump(exclude_none=True).items() if v != getattr(item, k)}
    if not alteracoes:
        return item_out(item)
    antes = {k: getattr(item, k) for k in alteracoes}

    texto = {k: alteracoes[k] for k in ("nome", "descricao") if k in alteracoes}
    payload = None
    if texto:
        try:
            payload = montar_put_item(item.raw, **texto)
        except PayloadIncompleto as e:
            raise HTTPException(status.HTTP_409_CONFLICT, str(e))

    muts = [_registrar(db, u, item, k, antes[k], v) for k, v in alteracoes.items()]
    db.commit()  # registro da mutacao antes do envio

    provider = provider_catalogo(db)
    try:
        if payload is not None:
            provider.put_item(loja.merchant_id, payload)
        if "preco" in alteracoes:
            provider.atualizar_preco_lote(loja.merchant_id, [(item.ifood_id, alteracoes["preco"])])
        if "status" in alteracoes:
            provider.atualizar_status_lote(loja.merchant_id, [(item.ifood_id, alteracoes["status"])])
    except ErroIfood as e:
        _falhou(db, muts, e, antes)

    raw = copy.deepcopy(payload if payload is not None else item.raw)
    if "preco" in alteracoes:
        raw["item"].setdefault("price", {})["value"] = round(alteracoes["preco"], 2)
    if "status" in alteracoes:
        raw["item"]["status"] = alteracoes["status"]
    item.raw = raw
    for k, v in alteracoes.items():
        setattr(item, k, v)
    item.atualizado_em = agora()
    for m in muts:
        m.estado = "ok"
    db.commit()
    return item_out(item)


class PrecoLote(BaseModel):
    item_id: int
    preco: float = Field(gt=0, le=100000)


class LotePrecoIn(BaseModel):
    itens: list[PrecoLote] = Field(min_length=1, max_length=LIMITE_LOTE)


class LoteStatusIn(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=LIMITE_LOTE)
    status: str

    @field_validator("status")
    @classmethod
    def _st(cls, v):
        if v not in STATUS_VALIDOS:
            raise ValueError("status deve ser AVAILABLE ou UNAVAILABLE")
        return v


def _aplicar_lote(db: Session, u: Usuario, campo: str, novos: dict[int, object]) -> dict:
    itens = [item_ou_404(db, u, iid) for iid in novos]
    por_loja: dict[int, list[Item]] = defaultdict(list)
    for i in itens:
        if getattr(i, campo) != novos[i.id]:
            por_loja[i.loja_id].append(i)

    provider = provider_catalogo(db)
    ok, falhas = 0, []
    for loja_id, lista in por_loja.items():
        loja = db.get(Loja, loja_id)
        antes = {i.id: getattr(i, campo) for i in lista}
        muts = [_registrar(db, u, i, campo, antes[i.id], novos[i.id]) for i in lista]
        db.commit()
        try:
            pares = [(i.ifood_id, novos[i.id]) for i in lista]
            if campo == "preco":
                provider.atualizar_preco_lote(loja.merchant_id, pares)
            else:
                provider.atualizar_status_lote(loja.merchant_id, pares)
        except ErroIfood as e:
            db.rollback()
            for m in muts:
                m = db.merge(m)
                m.estado, m.erro = "falhou", str(e)[:500]
            db.commit()
            falhas.append({"loja_id": loja_id, "erro": str(e), "rollback": antes})
            continue
        for i in lista:
            v = novos[i.id]
            raw = copy.deepcopy(i.raw)
            if campo == "preco":
                raw["item"].setdefault("price", {})["value"] = round(float(v), 2)
            else:
                raw["item"]["status"] = v
            i.raw = raw
            setattr(i, campo, v)
            i.atualizado_em = agora()
        for m in muts:
            m.estado = "ok"
        db.commit()
        ok += len(lista)
    return {"atualizados": ok, "sem_mudanca": len(itens) - ok - sum(len(f["rollback"]) for f in falhas), "falhas": falhas}


@router.patch("/itens/lote/preco")
def lote_preco(dados: LotePrecoIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    return _aplicar_lote(db, u, "preco", {p.item_id: round(p.preco, 2) for p in dados.itens})


@router.patch("/itens/lote/status")
def lote_status(dados: LoteStatusIn, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    return _aplicar_lote(db, u, "status", {i: dados.status for i in dados.item_ids})


@router.get("/lojas/{loja_id}/mutacoes")
def mutacoes(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    loja = loja_ou_404(db, u, loja_id)
    ms = db.scalars(select(Mutacao).where(Mutacao.loja_id == loja.id).order_by(Mutacao.criado_em.desc()).limit(100)).all()
    return [
        {"id": m.id, "item_id": m.item_id, "campo": m.campo, "antes": m.antes, "depois": m.depois, "estado": m.estado,
         "erro": m.erro, "usuario": m.usuario.nome, "criado_em": m.criado_em.isoformat()}
        for m in ms
    ]
