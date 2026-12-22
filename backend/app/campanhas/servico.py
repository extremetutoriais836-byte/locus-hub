"""Campanhas com produto isca: criar, acompanhar e encerrar.

Como funciona no iFood: o limite vira ESTOQUE do produto (Catalogo > Estoque). O iFood
desconta a cada venda e pausa o item sozinho quando zera, mesmo com o painel fora do ar.
O painel le o estoque de tempos em tempos (e no botao "Atualizar agora"); quando ve que
zerou, pausa o item tambem pelo status (para ficar "Pausado" no Portal e no painel),
tira o controle de estoque (para o lojista poder reativar depois sem travar) e avisa o
gestor.
"""
from __future__ import annotations

import logging
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import engine
from ..escopo import escopo_lojas
from ..ifood.client import CatalogoProvider, ErroIfood, provider_catalogo
from ..models import REMOVIDO, Aviso, Campanha, CampanhaItem, ContatoWhatsapp, Item, Loja, Mutacao, Usuario, agora
from ..whatsapp.enviar import enviar
from ..whatsapp.interpretar import ItemRef
from .entender import LojaRef, Pedido, entender

log = logging.getLogger("locus_hub")
_tabelas = {"ok": None}


def tabelas_ok() -> bool:
    if _tabelas["ok"] is None:
        try:
            for m in (Campanha, CampanhaItem):
                m.__table__.create(engine, checkfirst=True)
            _tabelas["ok"] = True
        except Exception:
            log.exception("nao foi possivel criar as tabelas de campanhas")
            _tabelas["ok"] = False
    return _tabelas["ok"]


def exigir_tabelas():
    if not tabelas_ok():
        raise HTTPException(503, "As tabelas de campanhas ainda não existem no banco")


def _mut(db: Session, u_id: int, item: Item, campo: str, antes, depois, estado="ok", erro="") -> None:
    db.add(Mutacao(loja_id=item.loja_id, item_id=item.id, usuario_id=u_id, campo=campo, antes=str(antes), depois=str(depois), estado=estado, erro=erro[:500]))


def _set_status_local(item: Item, st: str) -> None:
    raw = dict(item.raw or {})
    raw["item"] = {**(raw.get("item") or {}), "status": st}
    item.raw = raw
    item.status = st
    item.atualizado_em = agora()


def _product_id(item: Item) -> str:
    return str(((item.raw or {}).get("item") or {}).get("productId") or "")


def itens_ativos(db: Session, loja_ids: list[int] | None = None) -> list[CampanhaItem]:
    q = select(CampanhaItem).join(Campanha).where(Campanha.estado == "ativa", CampanhaItem.estado == "vendendo")
    if loja_ids is not None:
        q = q.where(CampanhaItem.loja_id.in_(loja_ids))
    return list(db.scalars(q))


# ---------- criar ----------

def criar(db: Session, u: Usuario, acoes: list[dict], texto: str = "", origem: str = "painel", nome: str = "") -> Campanha:
    """acoes: [{item_id, limite}]. Cada item passa a vender no maximo `limite` unidades."""
    exigir_tabelas()
    if u.papel not in ("admin", "gestor"):
        raise HTTPException(403, "Seu acesso é só de leitura")
    visiveis = set(db.scalars(escopo_lojas(u).with_only_columns(Loja.id)))
    pares: list[tuple[Item, int]] = []
    for a in acoes:
        item = db.get(Item, int(a.get("item_id") or 0))
        if item is None or item.loja_id not in visiveis:
            raise HTTPException(404, "Item não encontrado")
        try:
            limite = int(a.get("limite"))
        except (TypeError, ValueError):
            raise HTTPException(422, f"Limite inválido para {item.nome}")
        if not 1 <= limite <= 99999:
            raise HTTPException(422, f"O limite de {item.nome} precisa ser de 1 a 99.999 vendas")
        if not _product_id(item):
            raise HTTPException(409, f"{item.nome}: sincronize a loja antes (faltam dados do iFood)")
        pares.append((item, limite))
    if not pares:
        raise HTTPException(422, "Nenhum produto isca para limitar")

    lojas = {i.loja_id for i, _ in pares}
    nomes_lojas = [db.get(Loja, lid).nome for lid in lojas]
    c = Campanha(nome=(nome or ("Isca · " + ", ".join(sorted(nomes_lojas))[:120]))[:160], pedido_texto=texto[:2000],
                 origem=origem, criado_por_id=u.id)
    db.add(c)
    db.flush()
    # Item que ja estava noutra campanha ativa: a regra nova substitui a antiga.
    ids = [i.id for i, _ in pares]
    for velho in db.scalars(select(CampanhaItem).join(Campanha).where(Campanha.estado == "ativa", CampanhaItem.estado == "vendendo", CampanhaItem.item_id.in_(ids))):
        velho.estado, velho.erro = "encerrado", f"Substituído pela campanha nº {c.id}"
    novos = [CampanhaItem(campanha_id=c.id, loja_id=i.loja_id, item_id=i.id, item_nome=i.nome, product_id=_product_id(i), limite=lim, restante=lim)
             for i, lim in pares]
    db.add_all(novos)
    db.commit()

    provider = provider_catalogo(db)
    por_loja: dict[int, list[CampanhaItem]] = defaultdict(list)
    for ci in novos:
        por_loja[ci.loja_id].append(ci)
    for loja_id, lista in por_loja.items():
        loja = db.get(Loja, loja_id)
        for ci in lista:
            item = db.get(Item, ci.item_id)
            try:
                provider.definir_estoque(loja.merchant_id, [(ci.product_id, ci.limite)])
                _mut(db, u.id, item, "estoque", "", ci.limite)
                if item.status != "AVAILABLE":  # isca precisa estar a venda
                    provider.atualizar_status_lote(loja.merchant_id, [(item.ifood_id, "AVAILABLE")])
                    _mut(db, u.id, item, "status", item.status, "AVAILABLE")
                    _set_status_local(item, "AVAILABLE")
                ci.lido_em = agora()
            except ErroIfood as e:
                ci.estado, ci.erro = "erro", f"O iFood recusou: {e}"[:500]
                _mut(db, u.id, item, "estoque", "", ci.limite, "falhou", str(e))
            db.commit()
    db.refresh(c)
    return c


# ---------- acompanhar ----------

def _avisar_esgotado(db: Session, c: Campanha, ci: CampanhaItem, loja: Loja) -> None:
    db.add(Aviso(loja_id=loja.id, tipo="isca", titulo=f"Produto isca esgotado: {ci.item_nome}",
                 detalhe=f"Vendeu as {ci.limite} unidades da campanha nº {c.id} e foi pausado.", origem="LOCUS", autor_id=c.criado_por_id))
    destinos = {c.criado_por_id, loja.gestor_id}
    for (tel,) in db.execute(select(ContatoWhatsapp.telefone).where(ContatoWhatsapp.usuario_id.in_([d for d in destinos if d]))):
        enviar(tel, f"🎯 *Isca esgotada* · {loja.nome}\n{ci.item_nome} vendeu as {ci.limite} unidades da campanha nº {c.id} e foi pausado no iFood.\n"
                    f"Para voltar a vender, reative no cardápio: {settings.hub_url}/#/cardapio/{loja.id}")


def atualizar(db: Session, itens: list[CampanhaItem], provider: CatalogoProvider | None = None) -> int:
    """Le o estoque no iFood. Devolve quantos itens esgotaram agora."""
    if not itens:
        return 0
    provider = provider or provider_catalogo(db)
    esgotados = 0
    por_loja: dict[int, list[CampanhaItem]] = defaultdict(list)
    for ci in itens:
        por_loja[ci.loja_id].append(ci)
    for loja_id, lista in por_loja.items():
        loja = db.get(Loja, loja_id)
        try:
            lido = provider.ler_estoque(loja.merchant_id, [ci.product_id for ci in lista])
        except ErroIfood as e:
            log.warning("estoque de %s nao lido: %s", loja.nome, e)
            continue
        for ci in lista:
            item = db.get(Item, ci.item_id)
            ci.lido_em = agora()
            qtd = lido.get(ci.product_id)
            if qtd is None:
                # Alguem tirou o controle de estoque no Portal: a campanha deixou de valer.
                ci.estado, ci.erro = "erro", "O limite foi removido no iFood (fora do painel). O item não será mais pausado sozinho."
                continue
            ci.restante = max(0, int(qtd))
            if ci.restante > 0:
                continue
            c = db.get(Campanha, ci.campanha_id)
            try:
                if item is not None and item.status != "UNAVAILABLE":
                    provider.atualizar_status_lote(loja.merchant_id, [(item.ifood_id, "UNAVAILABLE")])
                    _mut(db, c.criado_por_id, item, "status", item.status, "UNAVAILABLE")
                    _set_status_local(item, "UNAVAILABLE")
                provider.remover_estoque(loja.merchant_id, [ci.product_id])
            except ErroIfood as e:
                log.warning("isca %s esgotada mas nao pausada pelo painel: %s", ci.item_nome, e)  # o iFood ja pausou pelo estoque
            ci.estado, ci.pausado_em = "esgotado", agora()
            _avisar_esgotado(db, c, ci, loja)
            esgotados += 1
            if all(x.estado != "vendendo" for x in c.itens):
                c.estado, c.encerrada_em = "encerrada", agora()
        db.commit()
    return esgotados


# ---------- encerrar ----------

def encerrar(db: Session, u: Usuario, campanha: Campanha, reativar: bool = False, item_ids: list[int] | None = None) -> Campanha:
    """Tira o limite (o item volta a vender sem teto). Com reativar, volta a vender os que pausaram."""
    if u.papel not in ("admin", "gestor"):
        raise HTTPException(403, "Seu acesso é só de leitura")
    provider = provider_catalogo(db)
    alvo = [ci for ci in campanha.itens if (item_ids is None or ci.item_id in item_ids) and ci.estado != "encerrado"]
    por_loja: dict[int, list[CampanhaItem]] = defaultdict(list)
    for ci in alvo:
        por_loja[ci.loja_id].append(ci)
    erros = []
    for loja_id, lista in por_loja.items():
        loja = db.get(Loja, loja_id)
        try:
            com_limite = [ci.product_id for ci in lista if ci.estado in ("vendendo", "erro")]
            if com_limite:
                provider.remover_estoque(loja.merchant_id, com_limite)
            if reativar:
                for ci in lista:
                    item = db.get(Item, ci.item_id)
                    if item is not None and item.status != "AVAILABLE":
                        provider.atualizar_status_lote(loja.merchant_id, [(item.ifood_id, "AVAILABLE")])
                        _mut(db, u.id, item, "status", item.status, "AVAILABLE")
                        _set_status_local(item, "AVAILABLE")
        except ErroIfood as e:
            erros.append(f"{loja.nome}: {e}")
            continue
        for ci in lista:
            ci.estado = "encerrado"
    if all(ci.estado == "encerrado" for ci in campanha.itens):
        campanha.estado, campanha.encerrada_em = "encerrada", agora()
    db.commit()
    if erros:
        raise HTTPException(502, "O iFood recusou: " + "; ".join(erros))
    return campanha


# ---------- texto ----------

ESTADO_TXT = {"vendendo": "vendendo", "esgotado": "esgotou e foi pausado", "erro": "com problema", "encerrado": "limite retirado"}


def resumo(c: Campanha) -> str:
    linhas = []
    for ci in c.itens:
        if ci.estado == "vendendo":
            vendidas = ci.limite - (ci.restante if ci.restante is not None else ci.limite)
            linhas.append(f"• {ci.item_nome} ({ci.loja.nome}): {vendidas} de {ci.limite} vendidas, faltam {ci.restante if ci.restante is not None else ci.limite}")
        else:
            linhas.append(f"• {ci.item_nome} ({ci.loja.nome}): {ESTADO_TXT.get(ci.estado, ci.estado)}{' (' + ci.erro + ')' if ci.estado == 'erro' and ci.erro else ''}")
    return f"*Campanha nº {c.id}*{' (encerrada)' if c.estado == 'encerrada' else ''}\n" + "\n".join(linhas)


def lojas_ref(db: Session, u: Usuario) -> list[LojaRef]:
    return [LojaRef(l.id, l.nome) for l in db.scalars(escopo_lojas(u))]


def _itens_ref(db: Session):
    def f(loja_id: int) -> list[ItemRef]:
        return [ItemRef(i.id, i.nome, i.preco, i.status) for i in db.scalars(select(Item).where(Item.loja_id == loja_id, Item.status != REMOVIDO))]
    return f


def entender_pedido(db: Session, u: Usuario, texto: str, loja_fixa: Loja | None = None) -> Pedido:
    return entender(texto, lojas_ref(db, u), _itens_ref(db), LojaRef(loja_fixa.id, loja_fixa.nome) if loja_fixa else None)


def _campanhas_do_pedido(db: Session, u: Usuario, p: Pedido) -> list[Campanha]:
    visiveis = escopo_lojas(u).with_only_columns(Loja.id).scalar_subquery()
    q = select(Campanha).where(Campanha.id.in_(select(CampanhaItem.campanha_id).where(CampanhaItem.loja_id.in_(visiveis))))
    if p.campanha_id:
        return list(db.scalars(q.where(Campanha.id == p.campanha_id)))
    q = q.where(Campanha.estado == "ativa")
    if p.lojas:
        q = q.where(Campanha.id.in_(select(CampanhaItem.campanha_id).where(CampanhaItem.loja_id.in_([l.id for l in p.lojas]))))
    return list(db.scalars(q.order_by(Campanha.id.desc())))


def executar(db: Session, u: Usuario, texto: str, origem: str = "painel", loja_fixa: Loja | None = None) -> dict:
    """O agente: entende o pedido do gestor e executa. Devolve {ok, resposta, campanha}."""
    exigir_tabelas()
    p = entender_pedido(db, u, texto, loja_fixa)
    if p.tipo is None:
        return {"ok": False, "entendido": None, "resposta": "Não entendi como pedido de campanha. Exemplo: “na Açaí Centro, pausa o açaí 300ml quando vender 50”."}
    if p.tipo == "limite":
        if not p.acoes:
            return {"ok": False, "entendido": "limite", "resposta": p.duvida}
        c = criar(db, u, p.acoes, texto=texto, origem=origem)
        erros = [ci for ci in c.itens if ci.estado == "erro"]
        linhas = "\n".join(f"• {ci.item_nome} ({ci.loja.nome}): pausa depois de {ci.limite} vendas" + (" ⚠️ o iFood recusou" if ci.estado == "erro" else "") for ci in c.itens)
        resp = f"Feito! Campanha nº {c.id} ativa:\n{linhas}\n\nAviso quando cada isca esgotar."
        if p.duvida:
            resp += f"\n\n⚠️ {p.duvida}"
        if erros:
            resp += "\n\nAlguns itens não foram limitados porque o iFood recusou. Veja em " + f"{settings.hub_url}/#/campanhas"
        return {"ok": not erros, "entendido": "limite", "resposta": resp, "campanha": c.id}
    campanhas = _campanhas_do_pedido(db, u, p)
    if p.tipo == "consulta":
        if not campanhas:
            return {"ok": True, "entendido": "consulta", "resposta": "Nenhuma campanha ativa" + (" nessa loja." if p.lojas else " nas suas lojas.")}
        atualizar(db, [ci for c in campanhas for ci in c.itens if ci.estado == "vendendo"])
        return {"ok": True, "entendido": "consulta", "resposta": "\n\n".join(resumo(db.get(Campanha, c.id)) for c in campanhas[:5])}
    # encerrar
    if not campanhas:
        return {"ok": False, "entendido": "encerrar", "resposta": "Não achei campanha ativa para encerrar" + (f" com o nº {p.campanha_id}." if p.campanha_id else ".")}
    if len(campanhas) > 1 and not p.campanha_id:
        lista = "\n".join(f"• nº {c.id}: {c.nome}" for c in campanhas[:8])
        return {"ok": False, "entendido": "encerrar", "resposta": f"Tem {len(campanhas)} campanhas ativas. Qual encerrar? Responda, por exemplo, “encerra a campanha {campanhas[0].id}”.\n{lista}"}
    c = encerrar(db, u, campanhas[0], reativar=p.reativar)
    return {"ok": True, "entendido": "encerrar", "campanha": c.id,
            "resposta": f"Campanha nº {c.id} encerrada: os itens voltam a vender sem limite." + (" Os que estavam pausados foram reativados." if p.reativar else " Os que já tinham esgotado continuam pausados (peça “e volta os itens” para reativar).")}
