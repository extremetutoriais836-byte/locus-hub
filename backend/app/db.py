from __future__ import annotations

import os

from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from .config import settings


def _make_engine(url: str):
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    # Serverless: cada invocacao abre conexao nova; o pooler do Supabase (porta 6543)
    # faz o pooling, entao nao seguramos conexoes aqui.
    # prepare_threshold=None: sem prepared statements, exigencia do pooler em modo Transaction.
    args = {"prepare_threshold": None}
    if "sslmode=" not in url:
        args["sslmode"] = "require"
    return create_engine(url, poolclass=NullPool, connect_args=args)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    # DB_SCHEMA=locus no Supabase: tabelas fora do schema public, que a API REST do Supabase expoe.
    metadata = MetaData(schema=os.getenv("DB_SCHEMA") or None)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
