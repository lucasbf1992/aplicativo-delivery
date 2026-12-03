"""Autenticação OAuth2 client_credentials (POST /oauth/token) e cabeçalhos de webhook."""

from typing import Literal

from app.schemas.opendelivery.common import ODModel


class TokenRequest(ODModel):
    """Corpo form-urlencoded de POST /oauth/token."""

    client_id: str
    client_secret: str
    grant_type: Literal["client_credentials"] = "client_credentials"


class TokenResponse(ODModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: float | None = None


SCOPE = "od.all"

# Cabeçalhos obrigatórios nos webhooks (ex.: POST /v1/newEvent).
HEADER_APP_ID = "X-App-Id"
HEADER_MERCHANT_ID = "X-App-MerchantId"
# HMAC-SHA256 do corpo bruto, chave = client secret, hex minúsculo.
HEADER_SIGNATURE = "X-App-Signature"
# Polling: lista de merchants (até 100).
HEADER_POLLING_MERCHANTS = "x-polling-merchants"
# GET /v1/merchant: autenticação por chave.
HEADER_API_KEY = "X-API-KEY"
