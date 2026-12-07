"""Fixtures e helpers dos testes de pedidos (OA simulada com respx, seed, vínculo, eventos)."""

import json
from pathlib import Path

import httpx
import pytest
import respx

from app.core.security import sign_body

SEED = Path(__file__).resolve().parent.parent / "seed" / "restaurante_exemplo.json"
OA = "http://oa-teste"
SEGREDO = "segredo-teste-webhook"


@pytest.fixture
def seed() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


async def _vinculo(client, seed: dict) -> None:
    await client.post("/erp/merchants/import", json=seed)
    integracao = await client.post(
        "/erp/integrations", json={"nome": "OA", "base_url": OA, "app_id": "app-1"}
    )
    await client.post(
        f"/erp/merchants/{seed['id']}/integrations",
        json={
            "integration_id": integracao.json()["id"],
            "client_id": "cli-1",
            "client_secret": SEGREDO,
        },
    )


def _evento(event_id: str = "ev-1") -> bytes:
    return json.dumps(
        {
            "eventId": event_id,
            "eventType": "CREATED",
            "orderId": "ord-1",
            "orderURL": f"{OA}/v1/orders/ord-1",
            "createdAt": "2026-12-05T13:00:00Z",
        }
    ).encode()


def _cabecalhos(corpo: bytes, assinatura: str | None = None) -> dict:
    return {
        "X-App-Id": "app-1",
        "X-App-MerchantId": "",  # preenchido em cada teste
        "X-App-Signature": assinatura or sign_body(corpo, SEGREDO),
        "Content-Type": "application/json",
    }


PEDIDO_OA = {
    "id": "ord-1",
    "displayId": "1",
    "type": "DELIVERY",
    "lastEvent": "CREATED",
    "sendPreparing": True,
    "sendPickedUp": True,
    "sendDelivered": True,
}


def _pedido_oa(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=PEDIDO_OA)


@pytest.fixture(autouse=True)
def _reset_pedido_oa():
    PEDIDO_OA.update({"type": "DELIVERY", "lastEvent": "CREATED"})
    PEDIDO_OA.pop("sendTracking", None)
    yield


@pytest.fixture
def oa_mock():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{OA}/oauth/token").respond(
            200, json={"access_token": "tok", "expires_in": 3600, "token_type": "bearer"}
        )
        mock.put(url__startswith=f"{OA}/v1/merchantOnboarding").respond(204)
        mock.post(url__startswith=f"{OA}/v1/menuUpdated").respond(204)
        mock.get(f"{OA}/v1/orders/ord-1").mock(side_effect=_pedido_oa)
        yield mock


async def _vinculo_id(app, seed: dict) -> str:
    from sqlalchemy import select

    from app.models.integration import MerchantIntegrationRow

    async with app.state.db.sessionmaker() as session:
        return await session.scalar(
            select(MerchantIntegrationRow.id).where(
                MerchantIntegrationRow.merchant_id == seed["id"]
            )
        )


def _outra_loja(seed: dict) -> dict:
    """Cópia do seed com outro merchant e outros ids para todas as entidades (ids são globais)."""
    import re
    import uuid

    texto = json.dumps(seed)
    texto = texto.replace(seed["id"], "22222333000182-aaaa-bbbb-cccc-dddddddddddd")
    uuids = set(re.findall(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", texto))
    for antigo in uuids:
        texto = texto.replace(antigo, str(uuid.uuid5(uuid.NAMESPACE_URL, antigo)))
    return json.loads(texto)


def _evento_json(event_id: str, order_id: str = "ord-1") -> dict:
    return {
        "eventId": event_id,
        "eventType": "CREATED",
        "orderId": order_id,
        "orderURL": f"{OA}/v1/orders/{order_id}",
        "createdAt": "2026-12-05T13:00:00Z",
    }
