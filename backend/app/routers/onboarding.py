from __future__ import annotations

import secrets
import string
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..escopo import escopo_lojas, loja_ou_404
from ..models import Loja, Usuario, agora
from ..security import qualquer_papel, quem_edita, so_admin

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])

ALFABETO = string.ascii_uppercase.replace("O", "").replace("I", "") + "23456789"


def _codigo() -> str:
    return "LOC-" + "".join(secrets.choice(ALFABETO) for _ in range(6))


def mensagem_whatsapp(loja: Loja, codigo: str) -> str:
    nome = loja.responsavel_nome.split()[0] if loja.responsavel_nome else "tudo bem"
    return (
        f"Oi, {nome}! Aqui é da Locus. Para conectarmos a {loja.nome} ao nosso painel de gestão, "
        "precisamos da sua autorização no iFood. É rápido:\n\n"
        "1. Entre no Portal do Parceiro do iFood (portal.ifood.com.br)\n"
        "2. Vá em Apps > Permissões e procure o pedido de acesso da Locus\n"
        f"3. Confira o código de vínculo: *{codigo}*\n"
        "4. Toque em Aprovar\n\n"
        "A liberação leva até 10 minutos. Qualquer dúvida é só responder aqui."
    )


@router.get("")
def tabela(db: Session = Depends(get_db), u: Usuario = Depends(qualquer_papel)):
    lojas = db.scalars(escopo_lojas(u).options(selectinload(Loja.gestor)).order_by(Loja.status_conexao, Loja.nome)).all()
    cont = Counter(l.status_conexao for l in lojas)
    return {
        "contagem": {k: cont.get(k, 0) for k in ("pendente", "convidada", "conectada")},
        "lojas": [
            {
                "id": l.id, "nome": l.nome, "uf": l.uf, "gestor": l.gestor.nome if l.gestor else None,
                "responsavel": l.responsavel_nome, "whatsapp": l.responsavel_whatsapp,
                "status_conexao": l.status_conexao, "codigo_vinculo": l.codigo_vinculo,
                "codigo_gerado_em": l.codigo_gerado_em.isoformat() if l.codigo_gerado_em else None,
                "conectada_em": l.conectada_em.isoformat() if l.conectada_em else None,
            }
            for l in lojas
        ],
    }


@router.post("/{loja_id}/codigo")
def gerar_codigo(loja_id: int, db: Session = Depends(get_db), u: Usuario = Depends(quem_edita)):
    loja = loja_ou_404(db, u, loja_id)
    if loja.status_conexao == "conectada":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta loja já está conectada")
    loja.codigo_vinculo = _codigo()
    loja.codigo_gerado_em = agora()
    loja.status_conexao = "convidada"
    db.commit()
    numero = "".join(c for c in loja.responsavel_whatsapp if c.isdigit())
    msg = mensagem_whatsapp(loja, loja.codigo_vinculo)
    return {"codigo": loja.codigo_vinculo, "mensagem": msg, "whatsapp": numero, "status_conexao": loja.status_conexao}


class ConexaoIn(BaseModel):
    status_conexao: str


@router.patch("/{loja_id}")
def definir_status(loja_id: int, dados: ConexaoIn, db: Session = Depends(get_db), u: Usuario = Depends(so_admin)):
    """Ajuste manual (ate a homologacao, a confirmacao vem do proprio iFood)."""
    if dados.status_conexao not in ("pendente", "convidada", "conectada"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "status invalido")
    loja = loja_ou_404(db, u, loja_id)
    loja.status_conexao = dados.status_conexao
    loja.conectada_em = agora() if dados.status_conexao == "conectada" else None
    db.commit()
    return {"id": loja.id, "status_conexao": loja.status_conexao}
