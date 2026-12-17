"""Entende o pedido do lojista escrito no grupo de WhatsApp.

Regras simples e previsiveis (sem IA): o gestor sempre confere antes de aplicar, e pode
corrigir o que foi entendido. Exemplos que funcionam:

- "pausa o açaí 500ml e a coca lata"            -> pausar 2 itens
- "pode voltar o x-bacon"                        -> reativar
- "aumenta o x-salada para 29,90"                -> preco absoluto
- "sobe 10% o açaí 300ml" / "aumenta 2 reais..." -> preco relativo
- "muda o nome do x-tudo para X-Tudo Duplo"      -> nome

Mensagem sem nenhum desses pedidos (conversa normal do grupo) e ignorada.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

PARADAS = {"o", "a", "os", "as", "de", "do", "da", "dos", "das", "e", "com", "sem", "no", "na", "um", "uma", "pra", "para", "por", "favor", "pf", "pfv"}

R_NOME = re.compile(r"(?:muda|mudar|troca|trocar|altera|alterar|corrige|corrigir)\s+(?:o\s+)?nome\s+d[oa]s?\s+(.+?)\s+(?:para|pra|por)\s+(.+)$", re.I | re.S)
R_PAUSAR = re.compile(r"\b(pausa\w*|pause|desativ\w*|tira\w*|retira\w*|acabou|acabaram|sem estoque|esgot\w*|indisponi\w*|suspend\w*)\b", re.I)
R_VOLTAR = re.compile(r"\b(despaus\w*|reativ\w*|volt\w*|ativa|ativar|ative|libera\w*|chegou|disponibiliz\w*)\b", re.I)
R_PRECO = re.compile(r"\b(pre[cç]o\w*|valor\w*|aument\w*|sob[ea]\w*|subir|baix\w*|diminu\w*|reduz\w*|reajust\w*|cobra\w*|custa\w*)\b", re.I)
R_DESCE = re.compile(r"\b(baix\w*|diminu\w*|reduz\w*|desconto)\b", re.I)
R_PCT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
R_DELTA = re.compile(r"(?:\+|mais|menos|-)\s*(?:r\$\s*)?(\d+(?:[.,]\d{1,2})?)\s*(?:reais|real|conto)?", re.I)
R_REAIS = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*(?:reais|real|conto)\b", re.I)
R_SOBE = re.compile(r"\b(aument\w*|sob[ea]\w*|subir|acrescent\w*)\b", re.I)
R_ABS = re.compile(r"(?:\b(?:para|pra|por|custa\w*|cobra\w*|fica\w*)\s+(?:r\$\s*)?|r\$\s*)(\d+(?:[.,]\d{1,2})?)(?!\s*(?:ml|l|g|kg|cm)\b)", re.I)


def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(\d)\s+(ml|l|g|kg|cm)\b", r"\1\2", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return t.strip()


def _tokens(t: str) -> list[str]:
    return [p for p in normalizar(t).split() if p not in PARADAS]


def _num(v: str) -> float:
    return float(v.replace(".", "").replace(",", ".") if "," in v else v)


@dataclass
class ItemRef:
    id: int
    nome: str
    preco: float
    status: str


@dataclass
class Entendido:
    tipo: str | None  # status | preco | nome | None (nao e pedido)
    acoes: list[dict] = field(default_factory=list)
    duvida: str = ""  # o que o painel nao conseguiu entender (o gestor resolve)


TODOS = {"todos", "todas", "tudo"}


def _pontuar(item: ItemRef, trecho_tokens: set[str]) -> tuple[float, float, int]:
    tk = _tokens(item.nome)
    pedidos = trecho_tokens - TODOS
    acertos = sum(1 for t in tk if t in pedidos)
    if not tk or not pedidos:
        return 0, 0, 0
    return acertos / len(tk), acertos / len(pedidos), acertos


def achar_itens(trecho: str, itens: list[ItemRef]) -> list[ItemRef]:
    """Itens citados no trecho. "todos os açaí" devolve todos que batem; senao o melhor."""
    tks = set(_tokens(trecho))
    if tks & TODOS:
        return sorted([i for i in itens if (p := _pontuar(i, tks))[2] and p[1] >= 0.99], key=lambda i: i.nome)
    bons = []
    for i in itens:
        c_item, c_trecho, acertos = _pontuar(i, tks)
        if c_item >= 0.6 or (acertos >= 2 and c_trecho >= 0.6):
            bons.append((c_item + c_trecho, -len(_tokens(i.nome)), i))
    if not bons:
        return []
    bons.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [bons[0][2]]


def _trechos(texto: str) -> list[str]:
    partes = re.split(r"[\n;]|,(?!\d)|\s+e\s+(?=(?:o|a|os|as)?\s*\w)", texto)
    return [p.strip() for p in partes if p and p.strip()]


def _sem_numeros(t: str) -> str:
    return " ".join(p for p in _tokens(t) if not re.search(r"\d", p))


def interpretar(texto: str, itens: list[ItemRef]) -> Entendido:
    texto = (texto or "").strip()
    if not texto:
        return Entendido(None)

    m = R_NOME.search(texto)
    if m:
        alvo = achar_itens(m.group(1), itens)
        novo = m.group(2).strip().strip("\"'“”.").strip()
        if not alvo:
            return Entendido("nome", duvida=f"Não achei no cardápio o item “{m.group(1).strip()}”.")
        i = alvo[0]
        return Entendido("nome", [{"tipo": "nome", "item_id": i.id, "item": i.nome, "antes": i.nome, "depois": novo[:200]}])

    eh_preco = bool(R_PRECO.search(texto)) and bool(re.search(r"\d", texto))
    pausar, voltar = bool(R_PAUSAR.search(texto)), bool(R_VOLTAR.search(texto))
    if eh_preco:
        return _preco(texto, itens)
    if pausar or voltar:
        novo = "AVAILABLE" if voltar and not pausar else "UNAVAILABLE"
        acoes, nao_achados = [], []
        vistos: set[int] = set()
        anterior = ""
        for t in _trechos(texto):
            limpo = R_PAUSAR.sub(" ", R_VOLTAR.sub(" ", t))
            achados = achar_itens(limpo, itens) or (achar_itens(anterior + " " + limpo, itens) if anterior else [])
            anterior = _sem_numeros(limpo) or anterior
            if not achados and len(_tokens(limpo)) >= 1:
                nao_achados.append(limpo.strip())
            for i in achados:
                if i.id not in vistos:
                    vistos.add(i.id)
                    acoes.append({"tipo": "status", "item_id": i.id, "item": i.nome, "antes": i.status, "depois": novo})
        duvida = "" if acoes else "Não achei no cardápio qual item é (ou mais de um item combina com o que foi escrito)."
        return Entendido("status", acoes, duvida)
    return Entendido(None)


R_NUM = re.compile(r"(\d+(?:[.,]\d{1,2})?)(\s*(?:ml|l|g|kg|cm|un|unid|pe[cç]as?|fatias?)\b|\s*%)?", re.I)
R_MENOS = re.compile(r"(?:\bmenos|-)\s*(?:r\$\s*)?\d", re.I)
R_MAIS = re.compile(r"(?:\bmais|\+)\s*(?:r\$\s*)?\d", re.I)


def _regra(t: str) -> tuple[str, float] | None:
    """Valor do trecho: ("pct", 10) | ("delta", 2) | ("abs", 29.9) | None."""
    if m := R_PCT.search(t):
        return ("pct", _num(m.group(1)))
    if R_MAIS.search(t) or R_MENOS.search(t):
        m = R_DELTA.search(t)
        if m:
            return ("delta", _num(m.group(1)) * (-1 if R_MENOS.search(t) else 1))
    if (m := R_REAIS.search(t)) and R_SOBE.search(t) and not R_ABS.search(t):
        return ("delta", _num(m.group(1)))
    if m := R_ABS.search(t):
        return ("abs", _num(m.group(1)))
    if m := re.search(r"\b(\d+,\d{2})\b", t):
        return ("abs", _num(m.group(1)))
    soltos = [m.group(1) for m in R_NUM.finditer(t) if not m.group(2)]
    if re.search(r"\breais\b|r\$", t, re.I) and soltos:
        return ("abs", _num(soltos[-1]))
    return None


def _preco(texto: str, itens: list[ItemRef]) -> Entendido:
    desce = bool(R_DESCE.search(texto))
    trechos = _trechos(texto)
    regras = [_regra(t) for t in trechos]
    relativas = {r for r in regras if r and r[0] in ("pct", "delta")}
    comum = next(iter(relativas)) if len(relativas) == 1 else None
    acoes, vistos, anterior = [], set(), ""
    for t, regra in zip(trechos, regras):
        regra = regra or comum
        if regra is None:
            continue
        nome_trecho = re.sub(r"r\$\s*\d+(?:[.,]\d{1,2})?|\d+(?:[.,]\d+)?\s*%|\b\d+[.,]\d{1,2}\b|(?:\bpara|\bpra|\bpor|\bmais|\bmenos|\+|-)\s*\d+\b", " ", t, flags=re.I)
        nome_trecho = R_PRECO.sub(" ", nome_trecho)
        achados = achar_itens(nome_trecho, itens) or (achar_itens(anterior + " " + nome_trecho, itens) if anterior else [])
        anterior = _sem_numeros(nome_trecho) or anterior
        for i in achados:
            if i.id in vistos:
                continue
            tipo, v = regra
            if tipo == "pct":
                novo = i.preco * (1 - v / 100 if desce else 1 + v / 100)
            elif tipo == "delta":
                novo = i.preco - abs(v) if desce or v < 0 else i.preco + v
            else:
                novo = v
            novo = round(novo, 2)
            if novo <= 0 or novo == round(i.preco, 2):
                continue
            vistos.add(i.id)
            acoes.append({"tipo": "preco", "item_id": i.id, "item": i.nome, "antes": i.preco, "depois": novo})
    if not acoes:
        return Entendido("preco", duvida="Entendi que é mudança de preço, mas não achei o item ou o valor novo.")
    return Entendido("preco", acoes)
