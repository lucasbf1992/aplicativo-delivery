import hmac
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.services import catalogo


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in request.app.state.db.session():
        yield session


async def merchant_pela_chave(
    session: Annotated[AsyncSession, Depends(get_session)],
    x_api_key: Annotated[str | None, Header(alias="X-API-KEY")] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Identifica o merchant pela API key: `X-API-KEY: <chave>` ou `Authorization: Bearer <chave>`.

    A chave é procurada pelo hash SHA-256 no banco; o ID do merchant sai dela, sem parâmetro.
    """
    chave = x_api_key
    if not chave and authorization and authorization.lower().startswith("bearer "):
        chave = authorization[7:].strip()
    merchant_id = await catalogo.merchant_da_chave(session, chave) if chave else None
    if merchant_id is None:
        raise HTTPException(
            status_code=401,
            detail="API key ausente ou inválida",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return merchant_id


def exigir_admin(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Protege o /erp: `Authorization: Bearer <ERP_ADMIN_TOKEN>`. Sem token configurado, recusa."""
    esperado = request.app.state.settings.admin_token
    if not esperado:
        raise HTTPException(
            status_code=503,
            detail="ERP_ADMIN_TOKEN não configurado: o /erp fica indisponível até configurar",
        )
    enviado = ""
    if authorization and authorization.lower().startswith("bearer "):
        enviado = authorization[7:].strip()
    if not hmac.compare_digest(enviado.encode(), esperado.encode()):
        raise HTTPException(
            status_code=401,
            detail="token de administrador ausente ou inválido",
            headers={"WWW-Authenticate": "Bearer"},
        )
