"""Endpoints Open Delivery expostos pelo ERP (Software Service), sob /v1."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session, merchant_pela_chave
from app.core.security import verify_signature
from app.integrations.oa_client import OAErro
from app.models.integration import IntegrationRow, MerchantIntegrationRow
from app.schemas.opendelivery.event import Event
from app.services import catalogo, pedidos

router = APIRouter(prefix="/v1", tags=["open-delivery"])


@router.get("/merchant")
async def get_merchant(
    merchant_id: Annotated[str, Depends(merchant_pela_chave)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict:
    """Cardápio completo do merchant da API key (schema `Merchant` da spec v1.7.1)."""
    return (await catalogo.ler(session, merchant_id)).to_od()


__all__ = ["router"]


@router.post("/newEvent", status_code=200)
async def new_event(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    x_app_id: Annotated[str | None, Header(alias="X-App-Id")] = None,
    x_app_merchant_id: Annotated[str | None, Header(alias="X-App-MerchantId")] = None,
    x_app_signature: Annotated[str | None, Header(alias="X-App-Signature")] = None,
) -> Response:
    """Webhook da OA: valida cabeçalhos e HMAC do corpo bruto, grava o evento (sem duplicar)."""
    if not x_app_id or not x_app_merchant_id:
        raise HTTPException(401, "cabeçalhos X-App-Id e X-App-MerchantId são obrigatórios")
    vinculo = await session.scalar(
        select(MerchantIntegrationRow)
        .join(IntegrationRow, IntegrationRow.id == MerchantIntegrationRow.integration_id)
        .where(
            MerchantIntegrationRow.merchant_id == x_app_merchant_id,
            IntegrationRow.app_id == x_app_id,
        )
    )
    corpo = await request.body()
    if vinculo is None or not verify_signature(corpo, vinculo.client_secret, x_app_signature):
        raise HTTPException(401, "assinatura ou identificação inválida")
    try:
        evento = Event.model_validate_json(corpo)
    except ValidationError as e:
        raise HTTPException(422, "evento inválido") from e
    try:
        await pedidos.registrar_evento(
            request.app.state.db.sessionmaker, request.app.state.http, vinculo.id, evento
        )
    except OAErro as e:
        raise HTTPException(502, str(e)) from e
    return Response(status_code=200)
