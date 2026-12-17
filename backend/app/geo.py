"""Coordenadas aproximadas das lojas para o mapa.

O iFood nao entrega latitude/longitude da loja nas APIs que usamos, entao o ponto e
o centro da cidade com um deslocamento fixo por loja (ate ~4 km), so para as lojas
da mesma cidade nao ficarem empilhadas. Quando houver endereco real, troque aqui.
"""
from __future__ import annotations

import math
import random
import unicodedata

CIDADES = {
    ("AL", "maceio"): (-9.6498, -35.7089),
    ("AL", "arapiraca"): (-9.7525, -36.6611),
    ("AL", "marechal deodoro"): (-9.7101, -35.8950),
    ("AL", "maragogi"): (-9.0122, -35.2225),
    ("AL", "sao miguel dos milagres"): (-9.2650, -35.3720),
    ("AL", "penedo"): (-10.2903, -36.5861),
    ("AL", "rio largo"): (-9.4783, -35.8533),
    ("SC", "florianopolis"): (-27.5954, -48.5480),
    ("SC", "balneario camboriu"): (-26.9906, -48.6348),
    ("SC", "joinville"): (-26.3045, -48.8487),
    ("SC", "itajai"): (-26.9078, -48.6619),
    ("SC", "blumenau"): (-26.9194, -49.0661),
}
CENTRO_UF = {"AL": (-9.5713, -36.7820), "SC": (-27.2423, -50.2189)}


def _chave(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().strip().lower()


def coordenadas(loja_id: int, cidade: str, uf: str) -> tuple[float, float]:
    base = CIDADES.get((uf, _chave(cidade))) or CENTRO_UF.get(uf, (-14.235, -51.925))
    r = random.Random(loja_id * 7919)
    raio_km = 4.0 * math.sqrt(r.random())
    ang = r.uniform(0, 2 * math.pi)
    dlat = raio_km / 111.0 * math.sin(ang)
    dlon = raio_km / (111.0 * math.cos(math.radians(base[0]))) * math.cos(ang)
    return round(base[0] + dlat, 5), round(base[1] + dlon, 5)
