"""Entende o pedido do gestor, em linguagem livre, para campanhas com produto isca.

Regras simples e previsiveis (sem IA). Exemplos que funcionam:

- "na Açaí da Dai Pajuçara, pausa o açaí 300ml quando vender 50"
- "campanha isca: Smash Prime, smash clássico 30 e fritas 20"
- "quando sair 40 açaí 500ml nas lojas Acai Centro e Acai Farol, pausa"
- "limita o duplo bacon a 25 vendas na Burger Orla"
- "encerra a campanha 3" / "tira o limite do açaí 300ml da Acai Centro e volta ele"
- "como está a campanha?"

A loja pode vir do grupo de WhatsApp (loja_fixa) ou do proprio texto. O que nao for
entendido volta como `duvida`, para o agente perguntar em vez de adivinhar.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..whatsapp.interpretar import ItemRef, achar_itens, normalizar

GENERICAS = {"da", "do", "de", "das", "dos", "e", "a", "o", "loja", "lojas"}

# Intencao de limite: "quando vender 50", "depois de 30 vendas", "limite 20", "isca"...
R_INTENCAO = re.compile(
    r"\b(quando (?:vender|venderem|sair|sairem|atingir|bater|chegar)|ao (?:vender|sair|atingir|bater)|depois de|apos|"
    r"limit\w*|isca|iscas|unidades|vendas|campanha|ate \d+)\b"
)
R_ENCERRAR = re.compile(r"\b(encerr\w*|termin\w*|finaliz\w*|cancel\w*|(?:tira\w*|remov\w*|retira\w*) (?:o |os )?limite\w*|sem limite)\b")
R_REATIVAR = re.compile(r"\b(volt\w*|reativ\w*|despaus\w*|libera\w*)\b")
R_CONSULTA = re.compile(r"\b(como (?:esta|estao|ta|tao|anda)|quanto (?:falta|resta|sobrou|vendeu)|status|situacao|resumo)\b")
R_NUM_CAMPANHA = re.compile(r"\bcampanha (?:n |numero |no )?(\d+)\b")

# Quantidade: numero solto, nunca colado em ml/g (ja juntados por normalizar) nem preco.
QTD_DEPOIS = r"(\d{1,5})(?!\d)(?! ?(?:ml|l|g|kg|cm|reais|real|conto)\b)(?!\d*(?:ml|l|g|kg|cm)\b)"
R_QTD_EXPLICITA = [
    re.compile(r"\b" + QTD_DEPOIS + r" (?:unidades?|unid|un|vendas?|pedidos?|saidas?|itens|produtos|vezes|pecas vendidas)\b"),
    re.compile(r"\b(?:vender|venderem|vendido|sair|sairem|atingir|bater|chegar a|chegar em|limite de|limite|limitado a|limitar a|limita a|limita em|"
               r"depois de|apos|ate|maximo de|maximo|max)\s+(?:as |os |a |o )?" + QTD_DEPOIS),
]
R_NUM_SOLTO = re.compile(r"(?<![\d,.])\b(\d{1,5})\b(?![.,]\d)")

PALAVRAS_COMANDO = re.compile(
    r"\b(quando|vender|venderem|vendido|sair|sairem|atingir|bater|chegar|ao|depois|apos|ate|limit\w*|campanha|unidades?|unid|un|"
    r"vendas?|pedidos?|saidas?|itens|produtos|vezes|maximo|max|pausa\w*|pause|pausado|pausar|na|no|nas|nos|loja|lojas|cada|em|a|o|de|da|do|"
    r"pf|por favor|favor|deixa|deixar|coloca|colocar|bota|botar|faz|fazer|nova|novo|cria|criar|item|produto)\b"
)


@dataclass
class LojaRef:
    id: int
    nome: str


@dataclass
class Pedido:
    tipo: str | None  # limite | encerrar | consulta | None (nao e comando de campanha)
    acoes: list[dict] = field(default_factory=list)  # limite: {loja_id, loja, item_id, item, limite}
    duvida: str = ""
    campanha_id: int | None = None  # encerrar/consulta: campanha citada pelo numero
    reativar: bool = False  # encerrar: voltar a vender os itens pausados
    lojas: list[LojaRef] = field(default_factory=list)  # lojas citadas no texto


def achar_lojas(texto_norm: str, lojas: list[LojaRef]) -> tuple[list[LojaRef], str]:
    """Lojas citadas pelo nome. Devolve as lojas e o texto sem o nome delas."""
    candidatas = []
    for l in lojas:
        n = normalizar(l.nome)
        if not n:
            continue
        m = re.search(r"\b" + re.escape(n) + r"\b", texto_norm)
        if m:
            candidatas.append((m.start(), m.end(), l))
    # Nomes mais longos primeiro: "point do acai centro" vence "acai centro" no mesmo trecho.
    candidatas.sort(key=lambda c: c[1] - c[0], reverse=True)
    escolhidas, ocupado = [], []
    for ini, fim, l in candidatas:
        if any(ini < f and fim > i for i, f in ocupado):
            continue
        ocupado.append((ini, fim))
        escolhidas.append((ini, l))
    restante = texto_norm
    for ini, fim in sorted(ocupado, reverse=True):
        restante = restante[:ini] + SEP + restante[fim:]
    return [l for _, l in sorted(escolhidas, key=lambda x: x[0])], restante


SEP = " xsepx "


def _normalizar_com_pausas(texto: str) -> str:
    """Como normalizar(), mas guarda onde havia quebra de linha, ponto e virgula, dois pontos e virgula."""
    return normalizar(re.sub(r"[\n;:]|,(?!\d)", SEP, texto or ""))


def _trechos(t: str) -> list[str]:
    partes = re.split(r"\bxsepx\b| e (?=\w)| mais (?=\w)| tambem ", t)
    return [p.strip() for p in partes if p and p.strip()]


def _qtd_explicita(t: str) -> tuple[int | None, str]:
    for r in R_QTD_EXPLICITA:
        m = r.search(t)
        if m:
            return int(m.group(1)), (t[: m.start()] + " " + t[m.end():])
    return None, t


def _limpar_para_item(t: str) -> str:
    return re.sub(r"\s+", " ", PALAVRAS_COMANDO.sub(" ", t)).strip()


def entender(texto: str, lojas: list[LojaRef], itens_da_loja, loja_fixa: LojaRef | None = None) -> Pedido:
    """`itens_da_loja(loja_id) -> list[ItemRef]`. `lojas` = lojas que quem pediu pode mexer."""
    t = _normalizar_com_pausas(texto)
    if not t.replace("xsepx", "").strip():
        return Pedido(None)
    citadas, sem_lojas = achar_lojas(t, lojas)
    num_campanha = R_NUM_CAMPANHA.search(t)

    if R_ENCERRAR.search(t) and (re.search(r"\b(campanha|limite\w*|isca\w*)\b", t)):
        return Pedido("encerrar", campanha_id=int(num_campanha.group(1)) if num_campanha else None,
                      reativar=bool(R_REATIVAR.search(t)), lojas=citadas or ([loja_fixa] if loja_fixa else []))
    if R_CONSULTA.search(t) and re.search(r"\b(campanha\w*|isca\w*|limite\w*)\b", t):
        return Pedido("consulta", campanha_id=int(num_campanha.group(1)) if num_campanha else None, lojas=citadas)
    if not R_INTENCAO.search(sem_lojas.replace("xsepx", " ")):
        return Pedido(None)

    alvo = citadas or ([loja_fixa] if loja_fixa else [])
    if not alvo:
        return Pedido("limite", duvida="Não entendi em qual loja. Escreva o nome da loja como está no painel, por exemplo “na Açaí Centro, pausa o açaí 300ml quando vender 50”.")

    corpo = R_NUM_CAMPANHA.sub(" ", sem_lojas)
    cardapios = {l.id: itens_da_loja(l.id) for l in alvo}
    pendentes: list[tuple[LojaRef, ItemRef]] = []  # itens ainda sem quantidade
    acoes: list[dict] = []
    vistos: set[tuple[int, int]] = set()
    qtds: set[int] = set()
    nao_achados: list[str] = []

    def anotar(pares, qtd):
        for loja, item in pares:
            if (loja.id, item.id) in vistos:
                continue
            vistos.add((loja.id, item.id))
            acoes.append({"loja_id": loja.id, "loja": loja.nome, "item_id": item.id, "item": item.nome, "limite": qtd})

    anterior = ""
    for trecho in _trechos(corpo):
        qtd, resto = _qtd_explicita(trecho)
        nome = _limpar_para_item(resto)
        pares = []
        if nome:
            for loja in alvo:
                achados = achar_itens(nome, cardapios[loja.id])
                if not achados and anterior:  # "açaí 300ml e 500ml": o segundo herda "açaí"
                    achados = achar_itens(anterior + " " + nome, cardapios[loja.id])
                pares += [(loja, i) for i in achados]
            anterior = " ".join(p for p in nome.split() if not re.search(r"\d", p)) or anterior
        if pares and qtd is None:
            # "smash classico 30": numero solto que nao faz parte do nome do item.
            nomes_itens = " ".join(normalizar(i.nome) for _, i in pares)
            soltos = [int(n) for n in R_NUM_SOLTO.findall(resto) if not re.search(r"\b" + n + r"\b", nomes_itens)]
            qtd = soltos[-1] if soltos else None
        if qtd is not None:
            qtds.add(qtd)
            if pares:
                # "açaí 300ml e 500ml até 50": os anteriores sem número ganham o mesmo limite.
                anotar(pendentes + pares, qtd)
                pendentes = []
            elif pendentes:
                anotar(pendentes, qtd)
                pendentes = []
            elif nome and not re.fullmatch(r"[\d ]+|iscas?|cada", nome):
                nao_achados.append(nome)
        elif pares:
            pendentes += pares
        elif nome and len(nome) > 2 and not re.fullmatch(r"[\d ]+|iscas?|cada", nome):
            nao_achados.append(nome)
    pendentes = [(l, i) for l, i in pendentes if (l.id, i.id) not in vistos]
    if pendentes:
        if len(qtds) == 1:
            anotar(pendentes, next(iter(qtds)))
        else:
            itens = ", ".join(sorted({i.nome for _, i in pendentes}))
            return Pedido("limite", acoes, duvida=f"Não entendi depois de quantas vendas pausar: {itens}.", lojas=alvo)
    acoes = [a for a in acoes if 0 < a["limite"] <= 99999]
    if not acoes:
        if not qtds:
            return Pedido("limite", duvida="Não entendi o produto nem depois de quantas vendas pausar.", lojas=alvo)
        return Pedido("limite", duvida="Não achei no cardápio " + ("dessa loja" if len(alvo) == 1 else "dessas lojas")
                      + (f" o item “{nao_achados[0]}”." if nao_achados else " o produto isca."), lojas=alvo)
    duvida = ""
    if len(alvo) > 1:
        faltam = [l.nome for l in alvo if not any(a["loja_id"] == l.id for a in acoes)]
        if faltam:
            duvida = "Não achei o produto em: " + ", ".join(faltam) + "."
    return Pedido("limite", acoes, duvida=duvida, lojas=alvo)
