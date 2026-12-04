"""Endpoints da Ordering Application que o ERP chama, no formato da spec v1.7.1.

Implementado: POST /oauth/token, PUT /v1/merchantOnboarding, POST /v1/menuUpdated (lê de volta
GET /v1/merchant do ERP com a API key recebida no onboarding) e GET /v1/merchantStatus.
Não implementado: polling, pedidos e logística (fases 4 em diante).
"""

import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.schemas.opendelivery import merchant as od
from app.schemas.opendelivery.auth import TokenResponse
from mock_oa.models import MockClienteRow, MockMerchantRow, MockTokenRow

router = APIRouter()

TOKEN_VALIDADE = timedelta(seconds=3600)
TIMEOUT_LEITURA = httpx.Timeout(10.0, connect=5.0)


def _agora() -> datetime:
    return datetime.now(UTC)


def _aware(valor: datetime) -> datetime:
    return valor.astimezone(UTC) if valor.tzinfo else valor.replace(tzinfo=UTC)


async def merchant_do_token(
    session: Annotated[AsyncSession, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Quem é o merchant do token Bearer. Token ausente, inválido ou vencido: 401."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "token ausente", headers={"WWW-Authenticate": "Bearer"})
    token = await session.get(MockTokenRow, authorization[7:].strip())
    if token is None or _aware(token.expires_at) <= _agora():
        raise HTTPException(
            401, "token inválido ou vencido", headers={"WWW-Authenticate": "Bearer"}
        )
    return token.merchant_id


@router.post("/oauth/token")
async def emitir_token(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    # Corpo application/x-www-form-urlencoded, lido direto: não exige python-multipart.
    campos = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items() if v}
    if campos.get("grant_type", "client_credentials") != "client_credentials":
        raise HTTPException(400, "grant_type não suportado")
    cliente = await session.get(MockClienteRow, campos.get("client_id", ""))
    segredo = campos.get("client_secret", "")
    if cliente is None or not hmac.compare_digest(cliente.client_secret, segredo):
        raise HTTPException(401, "credenciais inválidas")
    token = secrets.token_urlsafe(24)
    session.add(
        MockTokenRow(
            access_token=token,
            merchant_id=cliente.merchant_id,
            expires_at=_agora() + TOKEN_VALIDADE,
        )
    )
    await session.commit()
    return TokenResponse(access_token=token, expires_in=TOKEN_VALIDADE.total_seconds())


@router.put("/v1/merchantOnboarding", status_code=201)
async def onboarding(
    merchantId: Annotated[str, Query()],
    corpo: od.MerchantAPIInfo,
    dono: Annotated[str, Depends(merchant_do_token)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> od.MerchantAPIInfo:
    if dono != merchantId:
        raise HTTPException(403, "o token não pertence a este merchant")
    if corpo.getMerchantURL is None:
        raise HTTPException(400, "getMerchantURL é obrigatório")
    linha = await session.get(MockMerchantRow, merchantId)
    if linha is None:
        linha = MockMerchantRow(
            merchant_id=merchantId,
            oa_merchant_id=f"oa-{uuid4()}",
            criado_em=_agora(),
        )
        session.add(linha)
    linha.base_url = corpo.getMerchantURL.baseURL
    linha.api_key = corpo.getMerchantURL.apiKey
    await session.commit()
    return od.MerchantAPIInfo.model_validate(
        {
            "getMerchantURL": {"baseURL": linha.base_url},
            "orderingAppMerchantId": linha.oa_merchant_id,
        }
    )


@router.post("/v1/menuUpdated", status_code=204)
async def menu_atualizado(
    request: Request,
    dono: Annotated[str, Depends(merchant_do_token)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Corpo vazio, ou com entityType: a OA relê GET /v1/merchant do ERP.

    Só `merchantStatus` (abrir/fechar a loja) não relê: o mock aceita e não aplica.
    """
    corpo = await request.body()
    if corpo:
        aviso = od.MerchantUpdate.model_validate_json(corpo)
        if aviso.entityType is None and aviso.updatedObjects is None:
            return Response(status_code=204)
    linha = await session.get(MockMerchantRow, dono)
    if linha is None or linha.base_url is None or linha.api_key is None:
        raise HTTPException(409, "merchant ainda sem onboarding nesta OA")
    await _reler(request.app.state.http, linha)
    await session.commit()
    return Response(status_code=204)


async def _reler(http: httpx.AsyncClient, linha: MockMerchantRow) -> None:
    linha.ultima_leitura_em = _agora()
    try:
        resposta = await http.get(
            linha.base_url,
            headers={"X-API-KEY": linha.api_key},
            timeout=TIMEOUT_LEITURA,
        )
    except httpx.HTTPError as e:
        linha.ultimo_status = "FAIL"
        linha.ultimo_info = f"{type(e).__name__}: {e}"[:500]
        return
    if resposta.status_code != 200:
        linha.ultimo_status = "FAIL"
        linha.ultimo_info = f"GET /v1/merchant respondeu {resposta.status_code}"
        return
    try:
        merchant = od.Merchant.model_validate(resposta.json())
    except Exception as e:  # noqa: BLE001 - a OA registra o que não validou, sem derrubar nada
        linha.ultimo_status = "FAIL"
        linha.ultimo_info = f"merchant recebido não valida: {e}"[:500]
        return
    linha.ultimo_status = "SUCCESS"
    linha.ultimo_info = None
    linha.ultimo_last_update = merchant.lastUpdate.isoformat()
    linha.ultimo_snapshot = resposta.json()


@router.get("/v1/merchantStatus")
async def status_merchant(
    merchantId: Annotated[str, Query()],
    dono: Annotated[str, Depends(merchant_do_token)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> dict:
    if dono != merchantId:
        raise HTTPException(403, "o token não pertence a este merchant")
    linha = await session.get(MockMerchantRow, merchantId)
    if linha is None:
        raise HTTPException(404, "merchant desconhecido")
    if linha.ultima_leitura_em is None:
        return {
            "lastRead": _aware(linha.criado_em).isoformat(),
            "status": "PROCESSING",
            "moreInfo": "ainda não lido",
        }
    return {
        "lastRead": _aware(linha.ultima_leitura_em).isoformat(),
        "status": linha.ultimo_status,
        "moreInfo": linha.ultimo_info,
    }
