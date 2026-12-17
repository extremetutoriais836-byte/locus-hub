"""Envio de mensagens no WhatsApp.

- mock (padrao): nao envia nada; a mensagem fica registrada na solicitacao e aparece no painel.
- zapi: envia pela Z-API (instancia conectada ao WhatsApp da Locus).
"""
from __future__ import annotations

import logging

import httpx

from ..config import settings

log = logging.getLogger("locus_hub")


def enviar(destino: str, texto: str) -> bool:
    """Envia `texto` para um numero (5582...) ou grupo (id do grupo). Nunca levanta erro."""
    if not destino:
        return False
    if settings.whatsapp_provider != "zapi":
        log.info("whatsapp(mock) -> %s: %s", destino, texto)
        return True
    if not (settings.zapi_instance and settings.zapi_token):
        log.error("WHATSAPP_PROVIDER=zapi sem ZAPI_INSTANCE/ZAPI_TOKEN")
        return False
    url = f"https://api.z-api.io/instances/{settings.zapi_instance}/token/{settings.zapi_token}/send-text"
    headers = {"Client-Token": settings.zapi_client_token} if settings.zapi_client_token else {}
    try:
        r = httpx.post(url, json={"phone": destino, "message": texto}, headers=headers, timeout=15)
        r.raise_for_status()
        return True
    except Exception:
        log.exception("falha ao enviar WhatsApp para %s", destino)
        return False
