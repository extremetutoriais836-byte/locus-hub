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


class AvaliacaoCliente(Base):
    """Avaliacao deixada pelo cliente final num pedido (API de Reviews do iFood).

    `motivos` sao as etiquetas do que o cliente elogiou ou reclamou (atraso, comida
    fria...). A resposta fica registrada com autor e horario.
    """

    __tablename__ = "avaliacoes_clientes"

    id: Mapped[int] = mapped_column(primary_key=True)
    loja_id: Mapped[int] = mapped_column(ForeignKey("lojas.id"), index=True)
    ifood_id: Mapped[str] = mapped_column(String(64), index=True)
    pedido_codigo: Mapped[str] = mapped_column(String(20), default="")
    cliente: Mapped[str] = mapped_column(String(80), default="")
    criada_em: Mapped[datetime] = mapped_column(DateTime, index=True)
    nota: Mapped[int] = mapped_column(Integer)
    comentario: Mapped[str] = mapped_column(Text, default="")
    motivos: Mapped[list] = mapped_column(JSON, default=list)
    resposta: Mapped[str] = mapped_column(Text, default="")
    respondida_em: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    respondida_por_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True)

    loja: Mapped[Loja] = relationship()
    respondida_por: Mapped[Usuario | None] = relationship()
