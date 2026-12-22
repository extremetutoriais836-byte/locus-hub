"""Pedidos do lojista pelo WhatsApp com aprovacao do gestor.

Fluxo:
1. O lojista escreve no grupo ("pausa o açaí 500ml"). A Z-API manda a mensagem para
   /api/whatsapp/webhook.
2. O painel entende o pedido e cria uma Solicitacao pendente. Nada muda no iFood.
   Responde no grupo que o pedido foi para aprovacao e avisa o gestor da loja no
   WhatsApp dele.
3. O gestor aprova ou recusa: respondendo "SIM 12" / "NAO 12" no WhatsApp, ou pela tela
   Pedidos do WhatsApp (onde tambem pode corrigir o que foi entendido).
4. Aprovado: aplica pelo mesmo caminho do cardapio (mutacao registrada antes do envio,
   autor = gestor que aprovou) e avisa o grupo. Recusado: avisa o grupo com o motivo.
"""
from __future__ import annotations

import logging
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import engine
from ..escopo import escopo_lojas
from ..models import REMOVIDO, ContatoWhatsapp, GrupoWhatsapp, Item, Loja, Solicitacao, Usuario, agora
from .enviar import enviar
from ..campanhas.entender import LojaRef
from ..campanhas.entender import entender as entender_campanha
from .interpretar import Entendido, ItemRef, interpretar

log = logging.getLogger("locus_hub")
_tabelas = {"ok": None}
TIPOS = {"status", "preco", "nome", "limite"}


def tabelas_ok() -> bool:
    """Cria as tabelas na primeira vez (bancos antigos nao as tem)."""
    if _tabelas["ok"] is None:
        try:
            for m in (GrupoWhatsapp, ContatoWhatsapp, Solicitacao):
                m.__table__.create(engine, checkfirst=True)
            _tabelas["ok"] = True
        except Exception:
            log.exception("nao foi possivel criar as tabelas do WhatsApp")
            _tabelas["ok"] = False
    return _tabelas["ok"]


def so_digitos(t: str | None) -> str:
    return re.sub(r"\D", "", t or "")


def brl(v: float) -> str:
    return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def descrever(a: dict) -> str:
    if a["tipo"] == "status":
        return f"{'Pausar' if a['depois'] == 'UNAVAILABLE' else 'Reativar'} {a['item']}"
    if a["tipo"] == "preco":
        return f"{a['item']}: {brl(a['antes'])} → {brl(a['depois'])}"
    if a["tipo"] == "limite":
        return f"Pausar {a['item']} depois de {a['depois']} vendas"
    return f"Renomear {a['item']} para “{a['depois']}”"


def _lista(acoes: list[dict]) -> str:
    return "\n".join(f"• {descrever(a)}" for a in acoes)


def _registrar_envio(sol: Solicitacao, para: str, destino: str, texto: str) -> None:
    ok = enviar(destino, texto)
    sol.mensagens = [*(sol.mensagens or []), {"para": para, "texto": texto, "em": agora().isoformat(), "enviada": ok}]


def gestores_da_loja(db: Session, loja: Loja) -> list[tuple[Usuario, str]]:
    """Quem recebe o pedido no WhatsApp: o gestor da loja; sem gestor, os admins."""
    q = select(Usuario, ContatoWhatsapp.telefone).join(ContatoWhatsapp, ContatoWhatsapp.usuario_id == Usuario.id).where(Usuario.ativo.is_(True))
    q = q.where(Usuario.id == loja.gestor_id) if loja.gestor_id else q.where(Usuario.papel == "admin")
    return [(u, t) for u, t in db.execute(q).all() if t]


# ---------- entrada ----------

def registrar_pedido(db: Session, loja: Loja, texto: str, autor_nome: str = "", autor_telefone: str = "", grupo_id: str = "") -> Solicitacao | None:
    itens = db.scalars(select(Item).where(Item.loja_id == loja.id, Item.status != REMOVIDO)).all()
    refs = [ItemRef(i.id, i.nome, i.preco, i.status) for i in itens]
    camp = entender_campanha(texto, [LojaRef(loja.id, loja.nome)], lambda _: refs, LojaRef(loja.id, loja.nome))
    if camp.tipo == "limite":
        # "pausa o açaí quando vender 50": e limite de vendas (produto isca), nao pausa agora.
        ent = Entendido("limite", [{"tipo": "limite", "item_id": a["item_id"], "item": a["item"], "antes": None, "depois": a["limite"]} for a in camp.acoes], camp.duvida)
    else:
        ent = interpretar(texto, refs)
    if ent.tipo is None or (ent.tipo in ("preco", "limite") and not ent.acoes):
        return None  # conversa normal do grupo
    sol = Solicitacao(loja_id=loja.id, grupo_id=grupo_id, autor_nome=autor_nome[:120], autor_telefone=so_digitos(autor_telefone)[:20],
                      texto=texto[:2000], acoes=ent.acoes, resultado=ent.duvida, mensagens=[])
    db.add(sol)
    db.flush()
    if ent.acoes and grupo_id:
        _registrar_envio(sol, "grupo", grupo_id, f"Recebemos seu pedido (nº {sol.id}):\n{_lista(ent.acoes)}\n\nAssim que o gestor aprovar, avisamos aqui.")
    corpo = _lista(ent.acoes) if ent.acoes else f"⚠️ {ent.duvida} Abra o painel para completar."
    for u, tel in gestores_da_loja(db, loja):
        _registrar_envio(sol, primeiroNome(u.nome), tel,
            f"*Pedido nº {sol.id}* · {loja.nome}\n{autor_nome or 'O lojista'} pediu no grupo:\n“{texto[:500]}”\n\nO que vai mudar:\n{corpo}\n\n"
            + (f"Responda *SIM {sol.id}* para aprovar ou *NÃO {sol.id}* para recusar.\n" if ent.acoes else "")
            + f"Para conferir ou ajustar: {settings.hub_url}/#/pedidos")
    db.commit()
    return sol


def primeiroNome(n: str) -> str:
    return (n or "").strip().split(" ")[0]


def receber_webhook(db: Session, p: dict) -> dict:
    """Mensagem recebida pela Z-API (evento ReceivedCallback)."""
    if not tabelas_ok():
        return {"ok": False, "motivo": "tabelas indisponiveis"}
    if p.get("fromMe") or p.get("isNewsletter") or p.get("broadcast"):
        return {"ok": True, "ignorada": "enviada por nós"}
    texto = ((p.get("text") or {}).get("message") or "").strip()
    if not texto:
        return {"ok": True, "ignorada": "sem texto"}
    if p.get("isGroup"):
        gid = str(p.get("phone") or "")
        grupo = db.scalar(select(GrupoWhatsapp).where(GrupoWhatsapp.grupo_id == gid))
        if grupo is None:
            grupo = GrupoWhatsapp(grupo_id=gid, nome=(p.get("chatName") or "")[:160])
            db.add(grupo)
            db.commit()
        elif p.get("chatName") and grupo.nome != p["chatName"]:
            grupo.nome = p["chatName"][:160]
            db.commit()
        if not grupo.loja_id:
            return {"ok": True, "ignorada": "grupo sem loja vinculada"}
        loja = db.get(Loja, grupo.loja_id)
        tel = so_digitos(p.get("participantPhone"))
        contato = db.scalar(select(ContatoWhatsapp).where(ContatoWhatsapp.telefone == tel)) if tel else None
        if contato:
            # O gestor pode pedir a campanha no proprio grupo: executa na hora, sem aprovacao.
            u = db.get(Usuario, contato.usuario_id)
            r = _agente(db, u, texto, "grupo", loja)
            if r:
                enviar(gid, r["resposta"])
                return {"ok": True, "campanha": r.get("campanha"), "agente": r["entendido"]}
            return {"ok": True, "ignorada": "mensagem da equipe Locus"}
        sol = registrar_pedido(db, loja, texto, p.get("senderName") or "", tel, gid)
        return {"ok": True, "solicitacao": sol.id if sol else None}
    return responder_gestor(db, so_digitos(p.get("phone")), texto)


def _agente(db: Session, u: Usuario | None, texto: str, origem: str, loja: Loja | None = None) -> dict | None:
    """Pedido de campanha (produto isca) feito pela equipe. None se a mensagem nao e sobre isso."""
    from ..campanhas import servico as campanhas

    if u is None or not u.ativo or u.papel not in ("admin", "gestor") or not campanhas.tabelas_ok():
        return None
    try:
        r = campanhas.executar(db, u, texto, origem=origem, loja_fixa=loja)
    except HTTPException as e:
        return {"entendido": "erro", "resposta": f"Não consegui: {e.detail}"}
    return r if r.get("entendido") else None


R_RESPOSTA = re.compile(r"^\s*(sim|s|ok|aprovo|aprovado|pode|n[aã]o|n|recuso|recusado|nega)\b[\s#nº°:.-]*(\d+)?\s*(.*)$", re.I | re.S)


def responder_gestor(db: Session, telefone: str, texto: str) -> dict:
    contato = db.scalar(select(ContatoWhatsapp).where(ContatoWhatsapp.telefone == telefone))
    if contato is None:
        return {"ok": True, "ignorada": "numero desconhecido"}
    u = db.get(Usuario, contato.usuario_id)
    m = R_RESPOSTA.match(texto)
    if not (m and m.group(2)) and u is not None and u.ativo:
        # Nao e "SIM 12"/"NAO 12": pode ser um pedido de campanha ("na Açaí Centro, pausa o açaí 300ml quando vender 50").
        r = _agente(db, u, texto, "whatsapp")
        if r:
            enviar(telefone, r["resposta"])
            return {"ok": True, "campanha": r.get("campanha"), "agente": r["entendido"]}
    if not m or u is None or not u.ativo:
        return {"ok": True, "ignorada": "nao e resposta de aprovacao"}
    aprovar = m.group(1).lower() in {"sim", "s", "ok", "aprovo", "aprovado", "pode"}
    visiveis = escopo_lojas(u).with_only_columns(Loja.id).scalar_subquery()
    pend = select(Solicitacao).where(Solicitacao.estado == "pendente", Solicitacao.loja_id.in_(visiveis))
    if m.group(2):
        sol = db.scalar(pend.where(Solicitacao.id == int(m.group(2))))
    else:
        lista = db.scalars(pend).all()
        sol = lista[0] if len(lista) == 1 else None
        if len(lista) > 1:
            enviar(telefone, f"Você tem {len(lista)} pedidos esperando. Responda com o número, por exemplo *SIM {lista[0].id}*.")
            return {"ok": True, "ignorada": "mais de um pendente"}
    if sol is None:
        enviar(telefone, "Não achei esse pedido pendente. Confira o número em " + f"{settings.hub_url}/#/pedidos")
        return {"ok": True, "ignorada": "pedido nao encontrado"}
    try:
        decidir(db, sol, u, aprovar, motivo=(m.group(3) or "").strip(), pelo_whatsapp=telefone)
    except HTTPException as e:
        enviar(telefone, f"Não deu para {'aprovar' if aprovar else 'recusar'} o pedido nº {sol.id}: {e.detail}")
    return {"ok": True, "solicitacao": sol.id, "estado": sol.estado}


# ---------- decisao ----------

def validar_acoes(db: Session, sol: Solicitacao, acoes: list[dict]) -> list[dict]:
    limpas = []
    for a in acoes:
        tipo, item = a.get("tipo"), db.get(Item, int(a.get("item_id") or 0))
        if tipo not in TIPOS or item is None or item.loja_id != sol.loja_id:
            raise HTTPException(422, "Item ou tipo de mudança inválido")
        d = a.get("depois")
        if tipo == "status" and d not in ("AVAILABLE", "UNAVAILABLE"):
            raise HTTPException(422, "Status inválido")
        if tipo == "preco":
            try:
                d = round(float(d), 2)
            except (TypeError, ValueError):
                raise HTTPException(422, f"Preço inválido para {item.nome}")
            if not 0 < d <= 100000:
                raise HTTPException(422, f"Preço inválido para {item.nome}")
        if tipo == "nome":
            d = str(d or "").strip()[:200]
            if not d:
                raise HTTPException(422, "Nome vazio")
        if tipo == "limite":
            try:
                d = int(float(d))
            except (TypeError, ValueError):
                raise HTTPException(422, f"Limite inválido para {item.nome}")
            if not 1 <= d <= 99999:
                raise HTTPException(422, f"Limite inválido para {item.nome}")
        antes = {"status": item.status, "preco": item.preco, "nome": item.nome, "limite": None}[tipo]
        limpas.append({"tipo": tipo, "item_id": item.id, "item": item.nome, "antes": antes, "depois": d})
    return limpas


def _aplicar(db: Session, u: Usuario, acoes: list[dict]) -> list[str]:
    """Aplica pelo mesmo caminho do cardapio. Devolve a lista de erros."""
    from ..routers.cardapio import ItemPatch, _aplicar_lote, editar_item

    erros: list[str] = []
    for campo in ("status", "preco"):
        novos = {a["item_id"]: a["depois"] for a in acoes if a["tipo"] == campo}
        if novos:
            try:
                r = _aplicar_lote(db, u, campo, novos)
                erros += [f["erro"] for f in r["falhas"]]
            except HTTPException as e:
                erros.append(str(e.detail))
    limites = [{"item_id": a["item_id"], "limite": a["depois"]} for a in acoes if a["tipo"] == "limite"]
    if limites:
        from ..campanhas import servico as campanhas

        try:
            c = campanhas.criar(db, u, limites, texto="Pedido do lojista no WhatsApp", origem="grupo")
            erros += [f"{ci.item_nome}: {ci.erro}" for ci in c.itens if ci.estado == "erro"]
        except HTTPException as e:
            erros.append(str(e.detail))
    for a in (a for a in acoes if a["tipo"] == "nome"):
        try:
            editar_item(a["item_id"], ItemPatch(nome=a["depois"]), db, u)
        except HTTPException as e:
            d = e.detail
            erros.append(f"{a['item']}: {d.get('erro') if isinstance(d, dict) else d}")
    return erros


def decidir(db: Session, sol: Solicitacao, u: Usuario, aprovar: bool, acoes: list[dict] | None = None, motivo: str = "", pelo_whatsapp: str = "") -> Solicitacao:
    if u.papel not in ("admin", "gestor"):
        raise HTTPException(403, "Seu acesso é só de leitura")
    if db.scalar(escopo_lojas(u).where(Loja.id == sol.loja_id)) is None:
        raise HTTPException(404, "Pedido não encontrado")
    if sol.estado != "pendente":
        raise HTTPException(409, f"Este pedido já foi {'aplicado' if sol.estado == 'aplicada' else sol.estado}")
    loja = db.get(Loja, sol.loja_id)
    sol.decidido_por_id, sol.decidido_em, sol.motivo = u.id, agora(), motivo[:500]
    if not aprovar:
        sol.estado = "recusada"
        db.commit()
        if sol.grupo_id:
            _registrar_envio(sol, "grupo", sol.grupo_id, f"O pedido nº {sol.id} não foi aplicado." + (f"\n{motivo}" if motivo else " Seu gestor vai falar com você por aqui."))
        if pelo_whatsapp:
            _registrar_envio(sol, primeiroNome(u.nome), pelo_whatsapp, f"Ok, pedido nº {sol.id} ({loja.nome}) recusado. Avisei o grupo.")
        db.commit()
        return sol

    acoes = validar_acoes(db, sol, sol.acoes if acoes is None else acoes)
    if not acoes:
        raise HTTPException(422, "Não há nenhuma mudança para aplicar. Ajuste o pedido ou recuse.")
    sol.acoes = acoes
    sol.estado = "aplicando"
    db.commit()
    erros = _aplicar(db, u, acoes)
    sol = db.get(Solicitacao, sol.id)
    sol.estado = "erro" if erros else "aplicada"
    sol.resultado = "; ".join(erros)[:2000]
    if sol.grupo_id:
        _registrar_envio(sol, "grupo", sol.grupo_id,
            f"Pronto! Pedido nº {sol.id} aplicado no iFood:\n{_lista(acoes)}" if not erros
            else f"Tivemos um problema ao aplicar o pedido nº {sol.id} no iFood. Seu gestor já foi avisado e vai resolver.")
    if pelo_whatsapp:
        _registrar_envio(sol, primeiroNome(u.nome), pelo_whatsapp,
            f"Feito: pedido nº {sol.id} ({loja.nome}) aplicado." if not erros else f"O iFood recusou parte do pedido nº {sol.id}: {sol.resultado}")
    db.commit()
    return sol
