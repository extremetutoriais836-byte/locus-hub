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


def montar_put_item(raw: dict[str, Any], *, nome: str | None = None, descricao: str | None = None,
                    imagem: str | None = None) -> dict[str, Any]:
    """Retorna o corpo do PUT de item preservando tudo que nao foi editado."""
    validar_raw(raw)
    payload = copy.deepcopy(raw)
    produto = _produto_principal(payload)
    if nome is not None:
        produto["name"] = nome
    if descricao is not None:
        produto["description"] = descricao
    if imagem is not None:
        produto["imagePath"] = imagem
    return payload


def montar_put_opcao(raw: dict[str, Any], option_id: str, *, nome: str | None = None, imagem: str | None = None) -> dict[str, Any]:
    """PUT do item trocando nome/foto de UM complemento (o produto da opcao); o resto segue intacto."""
    validar_raw(raw)
    payload = copy.deepcopy(raw)
    opcao = next((o for o in payload["options"] if o.get("id") == option_id), None)
    if opcao is None:
        raise ItemInvalido("Complemento não encontrado neste item. Atualize o cardápio do iFood e tente de novo.")
    produto = next((p for p in payload["products"] if p.get("id") == opcao.get("productId")), None)
    if produto is None:
        raise PayloadIncompleto("Complemento sem produto no payload; sincronize a loja antes de editar.")
    if nome is not None:
        produto["name"] = _texto(nome, "o nome do complemento", LIMITE_TITULO)
    if imagem is not None:
        produto["imagePath"] = imagem
    return payload


# ---------------------------------------------------------------------------
# Criacao de item novo (com complementos, preco por canal e horario)
# ---------------------------------------------------------------------------
import re
import unicodedata
import uuid

LIMITE_TITULO = 100
LIMITE_DESCRICAO = 500
CONTEXTOS = {"DEFAULT": "Entrega", "WHITELABEL": "Cardápio digital", "INDOOR": "Consumo no local"}
DIAS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ItemInvalido(ValueError):
    """Dado do usuario que o iFood recusaria. A mensagem vai direto para a tela."""


def novo_id() -> str:
    return str(uuid.uuid4())


def codigo_externo(nome: str) -> str:
    base = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().upper()
    base = re.sub(r"[^A-Z0-9]+", "_", base).strip("_")[:24] or "ITEM"
    return f"{base}_{uuid.uuid4().hex[:6].upper()}"


def _texto(valor: str, campo: str, limite: int, obrigatorio: bool = True) -> str:
    v = (valor or "").strip()
    if obrigatorio and not v:
        raise ItemInvalido(f"Preencha {campo}.")
    if len(v) > limite:
        raise ItemInvalido(f"{campo[0].upper() + campo[1:]} pode ter no máximo {limite} caracteres (tem {len(v)}).")
    return v


def _preco(valor, campo: str, zero_ok: bool = False) -> float:
    try:
        v = round(float(valor), 2)
    except (TypeError, ValueError):
        raise ItemInvalido(f"{campo} precisa ser um número.")
    if v < 0 or (v == 0 and not zero_ok) or v > 100000:
        raise ItemInvalido(f"{campo} precisa ser maior que zero.")
    return v


def validar_horarios(turnos: list[dict] | None) -> list[dict] | None:
    """Converte [{dias:[...], inicio:'08:00', fim:'18:00'}] para shifts do iFood."""
    if not turnos:
        return None
    saida = []
    for t in turnos:
        ini, fim, dias = t.get("inicio", ""), t.get("fim", ""), t.get("dias") or []
        if not _HORA.match(ini or "") or not _HORA.match(fim or ""):
            raise ItemInvalido("Horário no formato HH:MM, por exemplo 08:00.")
        if ini >= fim:
            raise ItemInvalido("O horário de início precisa ser antes do fim.")
        if not dias or not set(dias) <= set(DIAS):
            raise ItemInvalido("Escolha pelo menos um dia da semana para o horário.")
        saida.append({"startTime": ini, "endTime": fim, **{d: d in dias for d in DIAS}})
    return saida


def validar_canais(canais: list[dict] | None) -> list[dict]:
    mods = []
    for c in canais or []:
        ctx = c.get("contexto")
        if ctx not in ("WHITELABEL", "INDOOR"):
            raise ItemInvalido("Canal inválido. Use Cardápio digital ou Consumo no local.")
        m: dict[str, Any] = {"catalogContext": ctx}
        if c.get("preco") not in (None, ""):
            m["price"] = {"value": _preco(c["preco"], f"O preço em {CONTEXTOS[ctx]}")}
        if c.get("status"):
            if c["status"] not in ("AVAILABLE", "UNAVAILABLE"):
                raise ItemInvalido("Situação do canal deve ser à venda ou pausado.")
            m["status"] = c["status"]
        if len(m) > 1:
            mods.append(m)
    return mods


def _montar_grupo(g: dict, produtos: list, grupos: list, opcoes: list, refs: list) -> None:
    """Valida um grupo de complementos e acrescenta grupo, opcoes e produtos das opcoes (UUID v4 novos)."""
    gnome = _texto(g.get("nome", ""), "o nome do grupo de complementos", LIMITE_TITULO)
    ops = [o for o in g.get("opcoes") or [] if (o.get("nome") or "").strip()]
    if not ops:
        raise ItemInvalido(f"O grupo “{gnome}” precisa de pelo menos uma opção.")
    try:
        mn, mx = int(g.get("min", 0)), int(g.get("max", 1))
    except (TypeError, ValueError):
        raise ItemInvalido(f"Mínimo e máximo do grupo “{gnome}” precisam ser números.")
    if mn < 0 or mx < 1 or mn > mx:
        raise ItemInvalido(f"No grupo “{gnome}”, o mínimo precisa ser menor ou igual ao máximo, e o máximo pelo menos 1.")
    if mn > len(ops):
        raise ItemInvalido(f"No grupo “{gnome}”, o mínimo ({mn}) é maior que o número de opções ({len(ops)}).")
    gid = novo_id()
    ids_op = []
    for o in ops:
        onome = _texto(o.get("nome", ""), "o nome da opção", LIMITE_TITULO)
        opid, oprod = novo_id(), novo_id()
        ost = o.get("status") or "AVAILABLE"
        if ost not in ("AVAILABLE", "UNAVAILABLE"):
            raise ItemInvalido(f"Situação de “{onome}” deve ser à venda ou pausado.")
        oproduto = {"id": oprod, "name": onome, "externalCode": codigo_externo(onome)}
        if o.get("imagem"):
            oproduto["imagePath"] = o["imagem"]
        produtos.append(oproduto)
        opcoes.append({"id": opid, "productId": oprod, "status": ost,
                       "price": {"value": _preco(o.get("preco", 0), f"O preço de “{onome}”", zero_ok=True)}})
        ids_op.append(opid)
    grupos.append({"id": gid, "name": gnome, "status": "AVAILABLE", "optionGroupType": "DEFAULT", "optionIds": ids_op})
    refs.append({"id": gid, "min": mn, "max": mx})


def montar_item_novo(
    *, categoria_id: str, nome: str, descricao: str = "", preco, codigo: str | None = None,
    complementos: list[dict] | None = None, canais: list[dict] | None = None, horarios: list[dict] | None = None,
    status: str = "AVAILABLE", imagem: str | None = None,
) -> dict[str, Any]:
    """Corpo do PUT /items para criar um item. Gera UUID v4 para tudo e valida antes de enviar."""
    nome = _texto(nome, "o nome", LIMITE_TITULO)
    descricao = _texto(descricao, "a descrição", LIMITE_DESCRICAO, obrigatorio=False)
    valor = _preco(preco, "O preço")
    if status not in ("AVAILABLE", "UNAVAILABLE"):
        raise ItemInvalido("Situação deve ser à venda ou pausado.")
    item_id, prod_id = novo_id(), novo_id()
    codigo = (codigo or "").strip() or codigo_externo(nome)
    if len(codigo) > 50:
        raise ItemInvalido("O código do PDV pode ter no máximo 50 caracteres.")
    produto: dict[str, Any] = {"id": prod_id, "name": nome, "externalCode": codigo}
    if descricao:
        produto["description"] = descricao
    if imagem:
        produto["imagePath"] = imagem
    produtos, grupos, opcoes, refs = [produto], [], [], []
    for g in complementos or []:
        _montar_grupo(g, produtos, grupos, opcoes, refs)
    if refs:
        produto["optionGroups"] = refs
    item: dict[str, Any] = {
        "id": item_id, "type": "DEFAULT", "categoryId": categoria_id, "status": status,
        "price": {"value": valor}, "externalCode": codigo, "productId": prod_id,
    }
    mods = validar_canais(canais)
    if mods:
        item["contextModifiers"] = mods
    shifts = validar_horarios(horarios)
    if shifts:
        item["shifts"] = shifts
    return {"item": item, "products": produtos, "optionGroups": grupos, "options": opcoes}


def montar_put_canais_horario(raw: dict[str, Any], *, canais: list[dict] | None, horarios: list[dict] | None) -> dict[str, Any]:
    """PUT de item existente trocando so canais e horario; o resto segue intacto."""
    validar_raw(raw)
    payload = copy.deepcopy(raw)
    item = payload["item"]
    if canais is not None:
        mods = validar_canais(canais)
        if mods:
            item["contextModifiers"] = mods
        else:
            item.pop("contextModifiers", None)
    if horarios is not None:
        shifts = validar_horarios(horarios)
        if shifts:
            item["shifts"] = shifts
        else:
            item.pop("shifts", None)
    return payload


def montar_put_novo_grupo(raw: dict[str, Any], grupo: dict) -> dict[str, Any]:
    """PUT do item existente acrescentando UM grupo de complementos; o resto segue intacto."""
    validar_raw(raw)
    payload = copy.deepcopy(raw)
    refs: list = []
    _montar_grupo(grupo, payload["products"], payload["optionGroups"], payload["options"], refs)
    principal = _produto_principal(payload)
    principal["optionGroups"] = list(principal.get("optionGroups") or []) + refs
    return payload
