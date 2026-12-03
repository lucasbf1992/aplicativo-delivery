"""Endpoints Open Delivery expostos pelo ERP (Software Service), sob /v1."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session, merchant_pela_chave
from app.services import catalogo

router = APIRouter(prefix="/v1", tags=["open-delivery"])


@router.get("/merchant")
async def get_merchant(
    merchant_id: Annotated[str, Depends(merchant_pela_chave)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict:
    """Cardápio completo do merchant da API key (schema `Merchant` da spec v1.7.1)."""
    return (await catalogo.ler(session, merchant_id)).to_od()


__all__ = ["router"]
