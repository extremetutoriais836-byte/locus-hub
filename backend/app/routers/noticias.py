from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .. import noticias as fonte
from ..models import Usuario
from ..security import qualquer_papel

router = APIRouter(prefix="/api/noticias", tags=["noticias"])


@router.get("")
def listar(_: Usuario = Depends(qualquer_papel)):
    return {"noticias": fonte.listar()}


@router.get("/{slug}")
def ler(slug: str, _: Usuario = Depends(qualquer_papel)):
    n = fonte.obter(slug)
    if n is None:
        raise HTTPException(404, "Notícia não encontrada")
    outras = [x for x in fonte.listar() if x["slug"] != slug][:3]
    return n | {"outras": outras}
