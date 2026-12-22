"""Sincronizacao de catalogo e operacao.

O iFood nao expoe log de auditoria de catalogo. A unica forma de saber que algo
mudou e comparar snapshots. Mudanca que bate com uma Mutacao bem-sucedida do
proprio painel vira aviso com origem LOCUS e autor; o resto vira EXTERNO:
sabemos o que e quando, nunca quem.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .ifood.client import CatalogoProvider, ErroIfood, provider_catalogo
from .ifood.payload import extrair_resumo
from .models import REMOVIDO, Aviso, CampanhaItem, Categoria, Item, Loja, Mutacao, Snapshot, SyncExecucao, agora

log = logging.getLogger("locus_hub")
JANELA_AUTORIA = timedelta(hours=6)
ROTULO_CAMPO = {"nome": "Nome", "descricao": "Descrição", "preco": "Preço", "status": "Status"}


def _fmt(campo: str, valor) -> str:
    if campo == "preco":
        return f"R$ {float(valor):.2f}".replace(".", ",")
    if campo == "status":
        return "a venda" if valor == "AVAILABLE" else "pausado"
    return str(valor)


def _snapshot_de(raws: list[dict]) -> dict[str, dict]:
    return {r["item"]["id"]: extrair_resumo(r) for r in raws}


def _autor(db: Session, loja_id: int, item: Item | None, campo: str, depois) -> int | None:
    if item is None:
        return None
    limite = agora() - JANELA_AUTORIA
    muts = db.scalars(
        select(Mutacao)
        .where(
            Mutacao.loja_id == loja_id, Mutacao.item_id == item.id, Mutacao.campo == campo,
            Mutacao.estado == "ok", Mutacao.criado_em >= limite,
        )
        .order_by(Mutacao.criado_em.desc())
    ).all()
    alvo = str(round(float(depois), 2)) if campo == "preco" else str(depois)
    for m in muts:
        if m.depois == alvo:
            return m.usuario_id
    return None


def sincronizar_loja(db: Session, loja: Loja, provider: CatalogoProvider | None = None) -> int:
    """Puxa catalogo e status, atualiza a copia local e gera avisos. Retorna avisos gerados."""
    provider = provider or provider_catalogo(db)
    raws = provider.listar_itens(loja.merchant_id)
    novo = _snapshot_de(raws)

    anterior = db.scalar(select(Snapshot).where(Snapshot.loja_id == loja.id).order_by(Snapshot.criado_em.desc(), Snapshot.id.desc()))
    itens = {i.ifood_id: i for i in db.scalars(select(Item).where(Item.loja_id == loja.id))}
    gerados = 0

    if anterior is not None:
        velho = anterior.conteudo
        for ifood_id, atual in novo.items():
            antes = velho.get(ifood_id)
            item = itens.get(ifood_id)
            if antes is None:
                criador = db.scalar(select(Mutacao.usuario_id).where(
                    Mutacao.loja_id == loja.id, Mutacao.item_id == item.id, Mutacao.campo == "criado")) if item else None
                db.add(Aviso(loja_id=loja.id, tipo="item_novo", titulo=f"Item novo: {atual['nome']}",
                             origem="LOCUS" if criador else "EXTERNO", autor_id=criador))
                gerados += 1
                continue
            for campo in ("preco", "status", "nome", "descricao"):
                a, d = antes.get(campo), atual.get(campo)
                if campo == "preco":
                    if a is not None and d is not None and abs(float(a) - float(d)) < 0.005:
                        continue
                elif a == d:
                    continue
                autor = _autor(db, loja.id, item, campo, d)
                db.add(
                    Aviso(
                        loja_id=loja.id,
                        tipo=campo,
                        titulo=f"{ROTULO_CAMPO[campo]} alterado: {atual['nome']}",
                        detalhe=f"{_fmt(campo, a)} → {_fmt(campo, d)}",
                        origem="LOCUS" if autor else "EXTERNO",
                        autor_id=autor,
                    )
                )
                gerados += 1
        for ifood_id, antes in velho.items():
            if ifood_id not in novo:
                db.add(Aviso(loja_id=loja.id, tipo="item_removido", titulo=f"Item removido: {antes['nome']}", origem="EXTERNO"))
                gerados += 1

    # Atualiza copia local a partir do iFood (fonte da verdade), guardando o raw completo.
    categorias = {c.ifood_id: c for c in db.scalars(select(Categoria).where(Categoria.loja_id == loja.id))}
    for r in raws:
        resumo = extrair_resumo(r)
        cat_raw = r.get("category") or {"id": r["item"].get("categoryId", "sem-categoria"), "name": "Sem categoria"}
        cat = categorias.get(cat_raw["id"])
        if cat is None:
            cat = Categoria(loja_id=loja.id, ifood_id=cat_raw["id"], nome=cat_raw.get("name", ""), ordem=len(categorias))
            db.add(cat)
            db.flush()
            categorias[cat.ifood_id] = cat
        item = itens.get(r["item"]["id"])
        if item is None:
            item = Item(loja_id=loja.id, categoria_id=cat.id, ifood_id=r["item"]["id"], **resumo, raw=r)
            db.add(item)
        else:
            item.nome, item.descricao, item.preco, item.status = resumo["nome"], resumo["descricao"], resumo["preco"], resumo["status"]
            item.raw = r
            item.categoria_id = cat.id
            item.atualizado_em = agora()
    # O iFood demora alguns segundos para listar um item recém-criado ou alterado: não apaga
    # o que mexemos há pouco. Item com histórico (alterações, campanhas) não pode ser apagado
    # sem perder a auditoria; fica marcado como REMOVIDO e some das telas.
    recente = agora() - timedelta(minutes=15)
    for ifood_id, item in itens.items():
        if ifood_id in novo:
            continue
        if item.atualizado_em and item.atualizado_em > recente:
            continue
        usado = db.scalar(select(Mutacao.id).where(Mutacao.item_id == item.id).limit(1)) or db.scalar(
            select(CampanhaItem.id).where(CampanhaItem.item_id == item.id).limit(1)
        )
        if usado:
            item.status = REMOVIDO
        else:
            db.delete(item)

    status = provider.status_loja(loja.merchant_id)
    if status is not None:
        if status.estado != loja.status_operacao and status.estado != "fechada_expediente":
            db.add(
                Aviso(
                    loja_id=loja.id, tipo="operacao", titulo=f"Operação: {status.estado.replace('_', ' ')}",
                    detalhe=status.detalhe, origem="EXTERNO",
                )
            )
            gerados += 1
        loja.status_operacao, loja.status_detalhe = status.estado, status.detalhe

    db.add(Snapshot(loja_id=loja.id, conteudo=novo))
    loja.sincronizada_em = agora()
    db.flush()
    return gerados


def sincronizar_lote(db: Session, origem: str, lote: int = 40) -> SyncExecucao:
    """Processa as `lote` lojas conectadas sincronizadas ha mais tempo."""
    execucao = SyncExecucao(origem=origem)
    db.add(execucao)
    lojas = db.scalars(
        select(Loja)
        .where(Loja.status_conexao == "conectada")
        .order_by(Loja.sincronizada_em.is_not(None), Loja.sincronizada_em, Loja.id)
        .limit(max(1, min(lote, 200)))
    ).all()
    provider = provider_catalogo(db)
    for loja in lojas:
        try:
            with db.begin_nested():
                execucao.avisos_gerados += sincronizar_loja(db, loja, provider)
        except ErroIfood:
            execucao.erros += 1
        execucao.lojas += 1
    db.commit()
    # Produtos isca: le o estoque das campanhas ativas e pausa/avisa as que zeraram.
    try:
        from .campanhas import servico as campanhas

        if campanhas.tabelas_ok():
            campanhas.atualizar(db, campanhas.itens_ativos(db), provider)
    except Exception:
        db.rollback()
        log.exception("falha ao atualizar campanhas")
    execucao = db.merge(execucao)
    execucao.terminado_em = agora()
    db.commit()
    return execucao
