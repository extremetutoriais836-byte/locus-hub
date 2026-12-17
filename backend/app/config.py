"""Configuracao lida do ambiente.

Regra de seguranca: com ENV=prod a API recusa inicializar sem JWT_SECRET.
Em dev usamos um segredo aleatorio por processo (nunca um valor fixo no repositorio),
entao um token de dev nao vale em outro processo nem em producao.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    env: str
    jwt_secret: str
    jwt_ttl_horas: int
    database_url: str
    metrics_provider: str
    catalog_provider: str
    ifood_client_id: str
    ifood_client_secret: str
    ifood_item_write_legacy: bool
    vendas_provider: str
    ifood_bi_client_id: str
    ifood_bi_client_secret: str
    ifood_bi_homologacao: bool
    ifood_loja_teste: str
    cron_secret: str
    sync_local: bool
    sync_interval_min: int
    whatsapp_provider: str
    zapi_instance: str
    zapi_token: str
    zapi_client_token: str
    whatsapp_webhook_token: str
    hub_url: str

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"


def load_settings() -> Settings:
    env = os.getenv("ENV", "dev").strip().lower()
    jwt_secret = os.getenv("JWT_SECRET", "").strip()
    if not jwt_secret:
        if env == "prod":
            raise ConfigError(
                "JWT_SECRET nao definido com ENV=prod. Gere um com "
                "python -c \"import secrets; print(secrets.token_hex(32))\" e configure a variavel."
            )
        jwt_secret = secrets.token_hex(32)
    elif env == "prod" and len(jwt_secret) < 32:
        raise ConfigError("JWT_SECRET precisa ter pelo menos 32 caracteres em producao.")

    cron_secret = os.getenv("CRON_SECRET", "").strip()
    if env == "prod" and not cron_secret:
        raise ConfigError("CRON_SECRET nao definido com ENV=prod.")

    return Settings(
        env=env,
        jwt_secret=jwt_secret,
        jwt_ttl_horas=int(os.getenv("JWT_TTL_HORAS", "12")),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./locus_hub.db"),
        metrics_provider=os.getenv("METRICS_PROVIDER", "mock"),
        catalog_provider=os.getenv("CATALOG_PROVIDER", "mock"),
        ifood_client_id=os.getenv("IFOOD_CLIENT_ID", ""),
        ifood_client_secret=os.getenv("IFOOD_CLIENT_SECRET", ""),
        ifood_item_write_legacy=os.getenv("IFOOD_ITEM_WRITE_LEGACY", "0") == "1",
        # Vendas (modulo Analytics/BI). O app de BI tem chave propria; sem ela usa a do catalogo.
        vendas_provider=os.getenv("VENDAS_PROVIDER", "mock").strip().lower(),
        ifood_bi_client_id=os.getenv("IFOOD_BI_CLIENT_ID", "").strip(),
        ifood_bi_client_secret=os.getenv("IFOOD_BI_CLIENT_SECRET", "").strip(),
        ifood_bi_homologacao=os.getenv("IFOOD_BI_HOMOLOGACAO", "0") == "1",
        ifood_loja_teste=os.getenv("IFOOD_LOJA_TESTE", "").strip(),
        cron_secret=cron_secret,
        sync_local=os.getenv("SYNC_LOCAL", "0") == "1",
        sync_interval_min=int(os.getenv("SYNC_INTERVAL_MIN", "30")),
        whatsapp_provider=os.getenv("WHATSAPP_PROVIDER", "mock").strip().lower(),
        zapi_instance=os.getenv("ZAPI_INSTANCE", "").strip(),
        zapi_token=os.getenv("ZAPI_TOKEN", "").strip(),
        zapi_client_token=os.getenv("ZAPI_CLIENT_TOKEN", "").strip(),
        whatsapp_webhook_token=os.getenv("WHATSAPP_WEBHOOK_TOKEN", "").strip(),
        hub_url=os.getenv("HUB_URL", "https://locus-hub.vercel.app").strip().rstrip("/"),
    )


settings = load_settings()
