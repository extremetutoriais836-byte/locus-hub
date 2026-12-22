from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def agora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


PAPEIS = ("admin", "gestor", "leitura")


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(120))
    senha_hash: Mapped[str] = mapped_column(String(255))
    papel: Mapped[str] = mapped_column(String(20))  # admin | gestor | leitura
    # Usuario de leitura enxerga a carteira deste gestor. Gestor enxerga a propria.
    carteira_de_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)


class Loja(Base):
    __tablename__ = "lojas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    merchant_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    cnpj: Mapped[str] = mapped_column(String(20), default="")
    segmento: Mapped[str] = mapped_column(String(60), default="")
    cidade: Mapped[str] = mapped_column(String(80), default="")
    uf: Mapped[str] = mapped_column(String(2), index=True)
    gestor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True, index=True)
    responsavel_nome: Mapped[str] = mapped_column(String(120), default="")
    responsavel_whatsapp: Mapped[str] = mapped_column(String(30), default="")

    # Onboarding: pendente -> convidada -> conectada
    status_conexao: Mapped[str] = mapped_column(String(20), default="pendente")
    codigo_vinculo: Mapped[str | None] = mapped_column(String(16), nullable=True)
    codigo_gerado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    conectada_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Operacao (vinda de merchant status do iFood)
    status_operacao: Mapped[str] = mapped_column(String(30), default="aberta")
    status_detalhe: Mapped[str] = mapped_column(String(200), default="")
    horario_abre: Mapped[str] = mapped_column(String(5), default="11:00")
    horario_fecha: Mapped[str] = mapped_column(String(5), default="23:00")

    sincronizada_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    gestor: Mapped[Usuario | None] = relationship(foreign_keys=[gestor_id])


class MetricaDiaria(Base):
    __tablename__ = "metricas_diarias"
    __table_args__ = (UniqueConstraint("loja_id", "data"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    data: Mapped[date] = mapped_column(Date, index=True)
    faturamento: Mapped[float] = mapped_column(Float, default=0)
    pedidos: Mapped[int] = mapped_column(Integer, default=0)
    cancelados: Mapped[int] = mapped_column(Integer, default=0)
    avaliacao_soma: Mapped[float] = mapped_column(Float, default=0)
    avaliacoes: Mapped[int] = mapped_column(Integer, default=0)


class Categoria(Base):
    __tablename__ = "categorias"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    ifood_id: Mapped[str] = mapped_column(String(64), index=True)
    nome: Mapped[str] = mapped_column(String(120))
    ordem: Mapped[int] = mapped_column(Integer, default=0)


REMOVIDO = "REMOVIDO"  # item que saiu do iFood mas tem histórico no Hub


class Item(Base):
    """Copia local do item do iFood.

    `raw` guarda o payload COMPLETO como veio do iFood (inclui contextModifiers,
    optionGroups, shifts, tags...). Toda escrita de texto parte dele, para que nada
    que nao foi editado seja perdido.
    """

    __tablename__ = "itens"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias.id"), index=True)
    ifood_id: Mapped[str] = mapped_column(String(64), index=True)
    nome: Mapped[str] = mapped_column(String(200))
    descricao: Mapped[str] = mapped_column(Text, default="")
    preco: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="AVAILABLE")  # AVAILABLE | UNAVAILABLE
    raw: Mapped[dict] = mapped_column(JSON, default=dict)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)

    categoria: Mapped[Categoria] = relationship()


class Mutacao(Base):
    """Registro de toda escrita feita pelo Locus Hub, gravado ANTES do envio ao iFood.

    Serve para (1) auditoria, (2) rollback na tela se o envio falhar e (3) atribuir
    autoria quando o diff de snapshot encontra a mudanca.
    """

    __tablename__ = "mutacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("itens.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    campo: Mapped[str] = mapped_column(String(30))
    antes: Mapped[str] = mapped_column(Text, default="")
    depois: Mapped[str] = mapped_column(Text, default="")
    estado: Mapped[str] = mapped_column(String(20), default="pendente")  # pendente | ok | falhou
    erro: Mapped[str] = mapped_column(Text, default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)

    usuario: Mapped[Usuario] = relationship()


class Snapshot(Base):
    __tablename__ = "snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)
    conteudo: Mapped[dict] = mapped_column(JSON)  # {ifood_id: {nome, descricao, preco, status}}


class Aviso(Base):
    __tablename__ = "avisos"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    tipo: Mapped[str] = mapped_column(String(30))  # preco | status | nome | descricao | item_novo | item_removido | operacao
    titulo: Mapped[str] = mapped_column(String(240))
    detalhe: Mapped[str] = mapped_column(Text, default="")
    # LOCUS = feito pelo painel (autor conhecido); EXTERNO = Portal do Parceiro ou outro sistema (autor desconhecido)
    origem: Mapped[str] = mapped_column(String(10), default="EXTERNO")
    autor_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)

    loja: Mapped[Loja] = relationship()
    autor: Mapped[Usuario | None] = relationship()


class Anotacao(Base):
    """Acompanhamento de uma loja pela equipe: quem assumiu, o que anotou e quando concluiu.

    E um historico (so cresce). A situacao atual da loja e o ultimo `assumiu`/`concluiu`.
    """

    __tablename__ = "anotacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    tipo: Mapped[str] = mapped_column(String(12))  # assumiu | nota | concluiu
    texto: Mapped[str] = mapped_column(Text, default="")
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)

    usuario: Mapped[Usuario] = relationship()


class AvisoLido(Base):
    __tablename__ = "avisos_lidos"
    __table_args__ = (UniqueConstraint("aviso_id", "usuario_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    aviso_id: Mapped[int] = mapped_column(ForeignKey("avisos.id"), index=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    lido_em: Mapped[datetime] = mapped_column(DateTime, default=agora)


class SyncExecucao(Base):
    __tablename__ = "sync_execucoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    iniciado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)
    terminado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    origem: Mapped[str] = mapped_column(String(20))  # local | cron | manual
    lojas: Mapped[int] = mapped_column(Integer, default=0)
    avisos_gerados: Mapped[int] = mapped_column(Integer, default=0)
    erros: Mapped[int] = mapped_column(Integer, default=0)


class MockCatalogoRemoto(Base):
    """Estado "do lado do iFood" usado pelo provider mock.

    Permite simular mudancas feitas no Portal do Parceiro (EXTERNO) sem loja real.
    """

    __tablename__ = "mock_catalogo_remoto"

    id: Mapped[int] = mapped_column(primary_key=True)
    merchant_id: Mapped[str] = mapped_column(String(64), index=True)
    ifood_id: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[dict] = mapped_column(JSON)



class GrupoWhatsapp(Base):
    """Grupo de WhatsApp da Locus com o lojista. Aparece sozinho na primeira mensagem
    recebida; o admin so escolhe a qual loja ele pertence."""

    __tablename__ = "whatsapp_grupos"

    id: Mapped[int] = mapped_column(primary_key=True)
    grupo_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    nome: Mapped[str] = mapped_column(String(160), default="")
    loja_id: Mapped[int | None] = mapped_column(ForeignKey("lojas.id"), nullable=True, index=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora)

    loja: Mapped[Loja | None] = relationship()


class ContatoWhatsapp(Base):
    """Numero de WhatsApp de um usuario do painel (para receber e responder aprovacoes)."""

    __tablename__ = "whatsapp_contatos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), unique=True)
    telefone: Mapped[str] = mapped_column(String(20), index=True)


class Solicitacao(Base):
    """Pedido de mudanca feito pelo lojista no grupo de WhatsApp.

    Nada vai para o iFood antes de um gestor aprovar. `acoes` e o que o painel entendeu
    da mensagem: [{"tipo": "preco"|"status"|"nome", "item_id", "item", "antes", "depois"}].
    """

    __tablename__ = "solicitacoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    grupo_id: Mapped[str] = mapped_column(String(80), default="")
    autor_nome: Mapped[str] = mapped_column(String(120), default="")
    autor_telefone: Mapped[str] = mapped_column(String(20), default="")
    texto: Mapped[str] = mapped_column(Text)
    acoes: Mapped[list] = mapped_column(JSON, default=list)
    # pendente | aplicada | recusada | erro
    estado: Mapped[str] = mapped_column(String(12), default="pendente", index=True)
    decidido_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)
    decidido_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    motivo: Mapped[str] = mapped_column(Text, default="")
    resultado: Mapped[str] = mapped_column(Text, default="")
    mensagens: Mapped[list] = mapped_column(JSON, default=list)  # o que o painel enviou no WhatsApp
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)

    loja: Mapped[Loja] = relationship()
    decidido_por: Mapped[Usuario | None] = relationship()


class Campanha(Base):
    """Campanha com produtos isca: cada item vende ate um limite e depois e pausado.

    O limite vira estoque no iFood (Catalogo > Estoque): o proprio iFood desconta a cada
    venda e pausa o item quando zera, mesmo que o painel esteja fora do ar.
    """

    __tablename__ = "campanhas"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    pedido_texto: Mapped[str] = mapped_column(Text, default="")  # o que o gestor escreveu
    origem: Mapped[str] = mapped_column(String(12), default="painel")  # painel | whatsapp | grupo
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    estado: Mapped[str] = mapped_column(String(12), default="ativa", index=True)  # ativa | encerrada
    criada_em: Mapped[datetime] = mapped_column(DateTime, default=agora, index=True)
    encerrada_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    criado_por: Mapped[Usuario] = relationship()
    itens: Mapped[list["CampanhaItem"]] = relationship(back_populates="campanha", order_by="CampanhaItem.id")


class CampanhaItem(Base):
    __tablename__ = "campanha_itens"

    id: Mapped[int] = mapped_column(primary_key=True)
    campanha_id: Mapped[int] = mapped_column(ForeignKey("campanhas.id"), index=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("itens.id"), index=True)
    item_nome: Mapped[str] = mapped_column(String(200), default="")
    product_id: Mapped[str] = mapped_column(String(64), default="")
    limite: Mapped[int] = mapped_column(Integer)
    restante: Mapped[int | None] = mapped_column(Integer, nullable=True)  # ultima leitura do estoque no iFood
    # vendendo | esgotado (limite atingido, item pausado) | erro | encerrado
    estado: Mapped[str] = mapped_column(String(12), default="vendendo", index=True)
    erro: Mapped[str] = mapped_column(Text, default="")
    pausado_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lido_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    campanha: Mapped[Campanha] = relationship(back_populates="itens")
    loja: Mapped[Loja] = relationship()
