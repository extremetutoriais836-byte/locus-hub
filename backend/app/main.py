from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import Base, SessionLocal, engine
from .routers import auth, avisos, campanhas, cardapio, noticias, onboarding, operacao, painel, pedidos, setup, sync, usuarios, vendas
from .sync import sincronizar_lote

log = logging.getLogger("locus_hub")
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


async def _scheduler_local():
    while True:
        await asyncio.sleep(settings.sync_interval_min * 60)
        try:
            db = SessionLocal()
            try:
                e = await asyncio.to_thread(sincronizar_lote, db, "local", 40)
                log.info("sync local: %s lojas, %s avisos, %s erros", e.lojas, e.avisos_gerados, e.erros)
            finally:
                db.close()
        except Exception:  # nunca derruba o servidor
            log.exception("falha no sync local")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    tarefa = asyncio.create_task(_scheduler_local()) if settings.sync_local else None
    yield
    if tarefa:
        tarefa.cancel()


app = FastAPI(title="Locus Hub", version="2.0.0", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

app.add_middleware(GZipMiddleware, minimum_size=1000)

for r in (auth, painel, cardapio, avisos, onboarding, sync, usuarios, setup, pedidos, campanhas, vendas, noticias, operacao):
    app.include_router(r.router)


@app.get("/api/health")
def health():
    banco = "ok"
    try:
        with engine.connect() as c:
            c.exec_driver_sql("select 1")
    except Exception as e:  # diagnostico sem expor a string de conexao
        banco = f"erro: {type(e).__name__}: {str(e).splitlines()[0][:160]}"
    return {"ok": banco == "ok", "banco": banco, "env": settings.env, "catalogo": settings.catalog_provider, "metricas": settings.metrics_provider, "vendas": settings.vendas_provider}


if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(FRONTEND / "index.html")
