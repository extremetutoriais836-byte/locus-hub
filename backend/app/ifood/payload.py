"""Montagem do payload de escrita de item.

Correcao do defeito mais grave do projeto original: o PUT de item no iFood
SUBSTITUI o item inteiro, e tudo que nao for enviado e apagado do cardapio do
cliente -- inclusive contextModifiers (preco/status por canal) e complementos
(optionGroups/options). O payload antigo mandava `optionGroups: []` e
`options: []` e nao incluia contextModifiers.

Aqui o payload parte SEMPRE do item completo como veio do iFood (`raw`) e so
troca os campos que o usuario editou. Qualquer outro campo segue intacto.
"""
from __future__ import annotations

import copy
from typing import Any

CAMPOS_TEXTO = ("nome", "descricao")


class PayloadIncompleto(ValueError):
    """O raw local nao tem a estrutura completa; escrever apagaria dados."""


def extrair_resumo(raw: dict[str, Any]) -> dict[str, Any]:
    item = raw.get("item") or {}
    produto = _produto_principal(raw)
    preco = (item.get("price") or {}).get("value")
    return {
        "nome": produto.get("name", ""),
        "descricao": produto.get("description", ""),
        "preco": float(preco) if preco is not None else 0.0,
        "status": item.get("status", "AVAILABLE"),
    }


def _produto_principal(raw: dict[str, Any]) -> dict[str, Any]:
    item = raw.get("item") or {}
    pid = item.get("productId")
    for p in raw.get("products") or []:
        if p.get("id") == pid:
            return p
    produtos = raw.get("products") or []
    return produtos[0] if produtos else {}


def validar_raw(raw: dict[str, Any]) -> None:
    """Recusa montar PUT a partir de um raw que nao parece completo."""
    if not isinstance(raw, dict) or "item" not in raw or not raw.get("products"):
        raise PayloadIncompleto("Item sem payload completo do iFood; sincronize a loja antes de editar.")
    for chave in ("optionGroups", "options"):
        if chave not in raw:
            raise PayloadIncompleto(f"Payload sem '{chave}'; sincronize a loja antes de editar.")


def montar_put_item(raw: dict[str, Any], *, nome: str | None = None, descricao: str | None = None) -> dict[str, Any]:
    """Retorna o corpo do PUT de item preservando tudo que nao foi editado."""
    validar_raw(raw)
    payload = copy.deepcopy(raw)
    produto = _produto_principal(payload)
    if nome is not None:
        produto["name"] = nome
    if descricao is not None:
        produto["description"] = descricao
    return payload
