"""Operacao da loja no iFood (modulo Merchant): pausas e horarios de funcionamento.

Endpoints oficiais (doc Merchant > Endpoints, dez/2026), base /merchant/v1.0:
- GET    /merchants                               lojas que autorizaram o app
- GET    /merchants/{id}                          detalhe da loja
- GET    /merchants/{id}/status                   estado por operacao
- GET    /merchants/{id}/interruptions            pausas ativas e futuras
- POST   /merchants/{id}/interruptions            cria pausa {description, start, end} -> 201
- DELETE /merchants/{id}/interruptions/{pid}      remove pausa -> 204
- GET    /merchants/{id}/opening-hours            [{"shifts": [{id, dayOfWeek, start, duration}]}]
- PUT    /merchants/{id}/opening-hours            {storeId, shifts} substitui tudo -> 201

Dois providers com a mesma interface, como no catalogo: o mock guarda o "lado iFood"
na tabela MockCatalogoRemoto (linhas com ifood_id comecando por "_merchant:") e repete
as validacoes do iFood (409 InterruptionOverlap, 400 em turnos sobrepostos).
"""
from __future__ import annotations

import copy
import re
import uuid
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import MockCatalogoRemoto
from .client import ErroIfood, IfoodCatalogo, MockCatalogo

DIAS_SEMANA = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
PAUSA_MIN = timedelta(minutes=1)
PAUSA_MAX = timedelta(days=7)
_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")
MINUTOS_SEMANA = 7 * 24 * 60


class DadoInvalido(ValueError):
    """Erro de validacao local, antes de chamar o iFood (vira 400 com a mensagem)."""


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _data(v: str) -> datetime:
    d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def validar_pausa(descricao: str, inicio: datetime, fim: datetime) -> None:
    if not (descricao or "").strip():
        raise DadoInvalido("Escreva o motivo da pausa.")
    if len(descricao) > 255:
        raise DadoInvalido("O motivo da pausa pode ter no máximo 255 caracteres.")
    if fim <= inicio:
        raise DadoInvalido("O fim da pausa precisa ser depois do início.")
    if fim - inicio < PAUSA_MIN:
        raise DadoInvalido("A pausa precisa ter pelo menos 1 minuto.")
    if fim - inicio > PAUSA_MAX:
        raise DadoInvalido("A pausa pode durar no máximo 7 dias.")


def _minuto(start: str) -> int:
    h, m = start.split(":")[:2]
    return int(h) * 60 + int(m)


def validar_turnos(turnos: list[dict[str, Any]]) -> None:
    """Mesmas regras do PUT /opening-hours: lista nao vazia, dia valido, inicio HH:MM(:SS),
    duracao > 0 e nenhum turno sobreposto (inclusive o que passa da meia-noite)."""
    if not turnos:
        raise DadoInvalido("Informe pelo menos um turno de funcionamento.")
    faixas = []
    for t in turnos:
        dia, start, dur = t.get("dayOfWeek"), str(t.get("start") or ""), t.get("duration")
        if dia not in DIAS_SEMANA:
            raise DadoInvalido(f"Dia da semana inválido: {dia}.")
        if not _HORA.match(start):
            raise DadoInvalido(f"Horário de abertura inválido: {start or 'vazio'}.")
        if not isinstance(dur, int) or dur <= 0:
            raise DadoInvalido("A duração do turno precisa ser maior que zero.")
        if dur > 24 * 60:
            raise DadoInvalido("Um turno pode durar no máximo 24 horas.")
        ini = DIAS_SEMANA.index(dia) * 1440 + _minuto(start)
        faixas.append((ini, ini + dur, dia))
    # Compara em minutos da semana; o turno de domingo que passa da meia-noite volta para segunda.
    expandidas = faixas + [(a + MINUTOS_SEMANA, b + MINUTOS_SEMANA, d) for a, b, d in faixas]
    expandidas.sort()
    for (a1, b1, d1), (a2, b2, d2) in zip(expandidas, expandidas[1:]):
        if a2 < b1:
            raise DadoInvalido("Há turnos que se sobrepõem. Ajuste os horários para não se cruzarem.")


def normalizar_turno(t: dict[str, Any]) -> dict[str, Any]:
    start = str(t["start"])
    return {"dayOfWeek": t["dayOfWeek"], "start": start if len(start) == 8 else start + ":00", "duration": int(t["duration"])}


class MockMerchant:
    """Lado iFood simulado para pausas e horarios."""

    HORARIO_PADRAO = [{"dayOfWeek": d, "start": "11:00:00", "duration": 660} for d in DIAS_SEMANA]

    def __init__(self, db: Session):
        self.db = db

    def _estado(self, merchant_id: str, chave: str, padrao):
        linha = self.db.scalar(select(MockCatalogoRemoto).where(
            MockCatalogoRemoto.merchant_id == merchant_id, MockCatalogoRemoto.ifood_id == f"_merchant:{chave}"))
        if linha is None:
            linha = MockCatalogoRemoto(merchant_id=merchant_id, ifood_id=f"_merchant:{chave}",
                                       payload={"_merchant": True, "dados": copy.deepcopy(padrao)})
            self.db.add(linha)
            self.db.flush()
        return linha

    def _salvar(self, linha: MockCatalogoRemoto, dados) -> None:
        linha.payload = {"_merchant": True, "dados": dados}
        self.db.flush()

    def listar_pausas(self, merchant_id: str) -> list[dict[str, Any]]:
        MockCatalogo(self.db)._checar_falha()
        linha = self._estado(merchant_id, "pausas", [])
        agora = datetime.now(timezone.utc)
        vivas = [p for p in linha.payload["dados"] if _data(p["end"]) > agora]
        if len(vivas) != len(linha.payload["dados"]):
            self._salvar(linha, vivas)
        return copy.deepcopy(vivas)

    def criar_pausa(self, merchant_id: str, descricao: str, inicio: datetime, fim: datetime) -> dict[str, Any]:
        atuais = self.listar_pausas(merchant_id)
        for p in atuais:
            if inicio < _data(p["end"]) and _data(p["start"]) < fim:
                raise ErroIfood("POST interruptions -> 409", 409, "InterruptionOverlap", "Pausa sobrepõe com outra existente")
        nova = {"id": str(uuid.uuid4()), "description": descricao, "start": _iso(inicio), "end": _iso(fim)}
        self._salvar(self._estado(merchant_id, "pausas", []), atuais + [nova])
        return copy.deepcopy(nova)

    def remover_pausa(self, merchant_id: str, pausa_id: str) -> None:
        MockCatalogo(self.db)._checar_falha()
        linha = self._estado(merchant_id, "pausas", [])
        self._salvar(linha, [p for p in linha.payload["dados"] if p["id"] != pausa_id])

    def ler_horarios(self, merchant_id: str) -> list[dict[str, Any]]:
        MockCatalogo(self.db)._checar_falha()
        return copy.deepcopy(self._estado(merchant_id, "horarios", self.HORARIO_PADRAO).payload["dados"])

    def salvar_horarios(self, merchant_id: str, turnos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        MockCatalogo(self.db)._checar_falha()
        try:
            validar_turnos(turnos)
        except DadoInvalido as e:
            raise ErroIfood("PUT opening-hours -> 400", 400, "BadRequest", str(e))
        novos = [{"id": str(uuid.uuid4()), **normalizar_turno(t)} for t in turnos]
        self._salvar(self._estado(merchant_id, "horarios", []), novos)
        return copy.deepcopy(novos)

    def listar_lojas(self) -> list[dict[str, Any]]:
        return []

    def detalhe_loja(self, merchant_id: str) -> dict[str, Any]:
        from ..models import Loja
        loja = self.db.scalar(select(Loja).where(Loja.merchant_id == merchant_id))
        if loja is None:
            raise ErroIfood("GET merchant -> 404", 404)
        return {"id": merchant_id, "name": loja.nome, "corporateName": loja.nome, "type": "RESTAURANT", "status": "AVAILABLE",
                "address": {"city": loja.cidade, "state": loja.uf, "country": "BR"},
                "operations": [{"name": "DELIVERY", "salesChannels": [{"name": "MARKETPLACE", "enabled": True}]}]}


class IfoodMerchant:
    def __init__(self, base: IfoodCatalogo | None = None):
        self.base = base or IfoodCatalogo()

    def _url(self, merchant_id: str, resto: str = "") -> str:
        return f"/merchant/v1.0/merchants/{merchant_id}{resto}"

    def listar_pausas(self, merchant_id: str) -> list[dict[str, Any]]:
        return list(self.base._req("GET", self._url(merchant_id, "/interruptions")) or [])

    def criar_pausa(self, merchant_id: str, descricao: str, inicio: datetime, fim: datetime) -> dict[str, Any]:
        corpo = {"description": descricao, "start": _iso(inicio), "end": _iso(fim)}
        # Sem retry: um POST repetido depois de timeout criaria pausa duplicada (o iFood devolveria 409).
        return self.base._req("POST", self._url(merchant_id, "/interruptions"), json=corpo, tentativas=1) or corpo

    def remover_pausa(self, merchant_id: str, pausa_id: str) -> None:
        # O iFood recusa remover uma pausa criada há poucos segundos (409 RecentlyCreatedInterruption).
        # Esperamos e tentamos de novo algumas vezes antes de devolver o erro.
        for n in range(4):
            try:
                self.base._req("DELETE", self._url(merchant_id, f"/interruptions/{pausa_id}"))
                return
            except ErroIfood as e:
                if (e.codigo or "").upper() != "RECENTLYCREATEDINTERRUPTION" or n == 3:
                    raise
                time.sleep(2)

    def ler_horarios(self, merchant_id: str) -> list[dict[str, Any]]:
        d = self.base._req("GET", self._url(merchant_id, "/opening-hours")) or []
        if isinstance(d, dict):
            d = [d]
        return [s for bloco in d for s in (bloco.get("shifts") or [])]

    def salvar_horarios(self, merchant_id: str, turnos: list[dict[str, Any]]) -> list[dict[str, Any]]:
        corpo = {"storeId": merchant_id, "shifts": [normalizar_turno(t) for t in turnos]}
        d = self.base._req("PUT", self._url(merchant_id, "/opening-hours"), json=corpo) or {}
        return d.get("shifts") or corpo["shifts"]

    def detalhe_loja(self, merchant_id: str) -> dict[str, Any]:
        return self.base._req("GET", self._url(merchant_id)) or {}

    def listar_lojas(self) -> list[dict[str, Any]]:
        saida, pagina = [], 1
        while True:
            lote = self.base._req("GET", f"/merchant/v1.0/merchants?page={pagina}&size=100") or []
            saida += lote
            if len(lote) < 100 or pagina >= 50:
                return saida
            pagina += 1


def provider_merchant(db: Session):
    # Segue o mesmo interruptor do catalogo: os dois modulos sao homologados juntos.
    if settings.catalog_provider == "ifood":
        return IfoodMerchant()
    return MockMerchant(db)


MENSAGENS = {
    "INTERRUPTIONOVERLAP": "Já existe uma pausa nesse horário. Remova a pausa atual ou escolha outro horário.",
    "RECENTLYCREATEDINTERRUPTION": "O iFood só deixa remover a pausa alguns segundos depois de criada. Espere um pouco e clique de novo.",
}
POR_STATUS = {
    400: "O iFood recusou os horários",
    401: "O acesso ao iFood expirou. Tente de novo; se continuar, avise o administrador.",
    403: "Esta loja não autorizou a Locus a mexer na operação dela no iFood.",
    404: "O iFood não encontrou esta pausa. Atualize a tela e veja se ela já acabou.",
    409: MENSAGENS["INTERRUPTIONOVERLAP"],
    429: "O iFood pediu para esperar um pouco. Tente de novo em 1 minuto.",
}


def mensagem(e: ErroIfood) -> str:
    base = MENSAGENS.get((e.codigo or "").upper()) or POR_STATUS.get(e.status or 0)
    if base is None:
        return "O iFood está instável agora. Tente de novo em alguns minutos."
    if e.status == 400:
        return f"{base}: {e.detalhe}" if e.detalhe else base + "."
    return base
