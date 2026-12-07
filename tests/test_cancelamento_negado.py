"""Cancelamento negado não encerra o pedido: o ERP segue até CONCLUDED (andamento ≠ lastEvent)."""

import json

import httpx
from sqlalchemy import select

from app.models.pedido import AcaoPedidoRow
from app.services import acoes
from tests.helpers_pedidos import OA, PEDIDO_OA, _cabecalhos, _vinculo


def _evento_tipo(event_id: str, tipo: str) -> bytes:
    return json.dumps(
        {
            "eventId": event_id,
            "eventType": tipo,
            "orderId": "ord-1",
            "orderURL": f"{OA}/v1/orders/ord-1",
            "createdAt": "2026-12-07T13:00:00Z",
        }
    ).encode()


async def _webhook(erp_client, seed, event_id: str, tipo: str) -> None:
    corpo = _evento_tipo(event_id, tipo)
    resposta = await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )
    assert resposta.status_code == 200, resposta.text


def _oa_passa_para(status: str, codigo: int = 204):
    """Resposta da OA simulada que também move o pedido dela para `status`."""

    def responder(request: httpx.Request) -> httpx.Response:
        PEDIDO_OA["lastEvent"] = status
        return httpx.Response(codigo)

    return responder


async def _status_no_erp(erp_client) -> str:
    return (await erp_client.get("/erp/orders/ord-1")).json()["dados"]["lastEvent"]


async def _filtro(erp_client, status: str) -> list[str]:
    itens = (await erp_client.get("/erp/orders", params={"status": status})).json()["itens"]
    return [p["id"] for p in itens]


async def _iniciar(erp_client, seed, oa_mock):
    """Pedido DELIVERY criado, confirmado pelo ERP, com o histórico de eventos gravado."""
    await _vinculo(erp_client, seed)
    await _webhook(erp_client, seed, "ev-c1", "CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").mock(side_effect=_oa_passa_para("CONFIRMED"))
    await _webhook(erp_client, seed, "ev-c2", "CONFIRMED")  # evento gravado depois, via webhook
    assert (await erp_client.post("/erp/orders/ord-1/confirm")).status_code == 204


async def _ate_concluido(erp_client, seed, oa_mock) -> None:
    """Após o cancelamento negado: o ERP avança até DELIVERED e a OA conclui o pedido."""
    oa_mock.post(f"{OA}/v1/orders/ord-1/readyForPickup").mock(
        side_effect=_oa_passa_para("READY_FOR_PICKUP")
    )
    oa_mock.post(f"{OA}/v1/orders/ord-1/dispatch").mock(side_effect=_oa_passa_para("DISPATCHED"))
    oa_mock.post(f"{OA}/v1/orders/ord-1/delivered").mock(side_effect=_oa_passa_para("DELIVERED"))
    for acao in ("readyForPickup", "dispatch", "delivered"):
        resposta = await erp_client.post(f"/erp/orders/ord-1/{acao}")
        assert resposta.status_code == 204, (acao, resposta.text)
    PEDIDO_OA["lastEvent"] = "CONCLUDED"  # a OA conclui pelo app
    await _webhook(erp_client, seed, "ev-fim", "CONCLUDED")
    assert await _status_no_erp(erp_client) == "CONCLUDED"


async def test_cancelamento_pedido_pelo_erp_negado_pelo_app_chega_a_concluido(
    erp_client, seed, oa_mock
):
    await _iniciar(erp_client, seed, oa_mock)
    oa_mock.post(f"{OA}/v1/orders/ord-1/requestCancellation").mock(
        side_effect=_oa_passa_para("CANCELLATION_REQUESTED", 202)
    )
    assert (
        await erp_client.post(
            "/erp/orders/ord-1/requestCancellation",
            json={"reason": "Item acabou", "code": "UNAVAILABLE_ITEM", "mode": "MANUAL"},
        )
    ).status_code == 204
    # O app nega: o pedido segue CONFIRMED na OA.
    PEDIDO_OA["lastEvent"] = "CANCELLATION_REQUEST_DENIED"
    await _webhook(erp_client, seed, "ev-neg1", "CANCELLATION_REQUEST_DENIED")

    # O filtro mostra o andamento, não o evento de cancelamento.
    assert await _filtro(erp_client, "CONFIRMED") == ["ord-1"]
    assert (await erp_client.get("/erp/orders/ord-1")).json()["status"] == "CONFIRMED"
    assert await _filtro(erp_client, "CANCELLATION_REQUEST_DENIED") == []
    # Não dá para pedir o cancelamento de novo depois de negado.
    recusado = await erp_client.post(
        "/erp/orders/ord-1/requestCancellation",
        json={"reason": "x", "code": "SYSTEMIC_ISSUES", "mode": "MANUAL"},
    )
    assert recusado.status_code == 422 and "negado" in recusado.json()["detail"]

    await _ate_concluido(erp_client, seed, oa_mock)
    assert await _filtro(erp_client, "CONCLUDED") == ["ord-1"]


async def test_cancelamento_pedido_pelo_app_negado_pelo_erp_chega_a_concluido(
    erp_client, seed, oa_mock
):
    await _iniciar(erp_client, seed, oa_mock)
    # O cliente pede o cancelamento pelo app.
    PEDIDO_OA["lastEvent"] = "ORDER_CANCELLATION_REQUEST"
    await _webhook(erp_client, seed, "ev-app1", "ORDER_CANCELLATION_REQUEST")
    # Enquanto ele aguarda, o ERP não pode pedir outro cancelamento.
    assert (
        await erp_client.post(
            "/erp/orders/ord-1/requestCancellation",
            json={"reason": "x", "code": "SYSTEMIC_ISSUES", "mode": "MANUAL"},
        )
    ).status_code == 422
    # O ERP nega o pedido do cliente.
    oa_mock.post(f"{OA}/v1/orders/ord-1/denyCancellation").mock(
        side_effect=_oa_passa_para("CANCELLED_DENIED")
    )
    negar = await erp_client.post(
        "/erp/orders/ord-1/denyCancellation",
        json={"reason": "Já saiu para entrega", "code": "OUT_FOR_DELIVERY"},
    )
    assert negar.status_code == 204
    await _webhook(erp_client, seed, "ev-neg2", "CANCELLED_DENIED")

    assert await _filtro(erp_client, "CONFIRMED") == ["ord-1"]
    assert await _filtro(erp_client, "CANCELLED_DENIED") == []
    await _ate_concluido(erp_client, seed, oa_mock)
    assert await _filtro(erp_client, "CONCLUDED") == ["ord-1"]


async def test_acao_manual_encerra_as_pendentes_do_pedido(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    await _webhook(erp_client, seed, "ev-p1", "CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").mock(
        side_effect=[httpx.Response(503), _oa_passa_para("CONFIRMED")]
    )
    assert (await erp_client.post("/erp/orders/ord-1/confirm")).status_code == 202  # pendente

    manual = await erp_client.post("/erp/orders/ord-1/confirm")

    assert manual.status_code == 204
    app = erp_client._transport.app
    async with app.state.db.sessionmaker() as session:
        linhas = (
            await session.scalars(select(AcaoPedidoRow).order_by(AcaoPedidoRow.criado_em))
        ).all()
    assert [(linha.estado) for linha in linhas] == ["SUBSTITUIDA", "OK"]
    assert await acoes.reenviar_pendentes(app.state.db.sessionmaker, app.state.http) == 0


NEGAR = {"reason": "Pedido já saiu", "code": "OUT_FOR_DELIVERY"}


async def _app_pede_cancelamento(erp_client, seed, oa_mock) -> None:
    """Cliente pede o cancelamento pelo app e a loja avança antes de responder (readyForPickup)."""
    await _iniciar(erp_client, seed, oa_mock)
    PEDIDO_OA["lastEvent"] = "ORDER_CANCELLATION_REQUEST"
    await _webhook(erp_client, seed, "ev-app2", "ORDER_CANCELLATION_REQUEST")
    oa_mock.post(f"{OA}/v1/orders/ord-1/readyForPickup").mock(
        side_effect=_oa_passa_para("READY_FOR_PICKUP")
    )
    assert (await erp_client.post("/erp/orders/ord-1/readyForPickup")).status_code == 204
    # O lastEvent já é de andamento, mas o cancelamento segue aguardando resposta.
    assert (await erp_client.get("/erp/orders/ord-1")).json()["status"] == "READY_FOR_PICKUP"


async def test_app_pede_loja_avanca_erp_nega_chega_a_concluido(erp_client, seed, oa_mock):
    await _app_pede_cancelamento(erp_client, seed, oa_mock)
    oa_mock.post(f"{OA}/v1/orders/ord-1/denyCancellation").mock(
        side_effect=_oa_passa_para("CANCELLED_DENIED")
    )
    resposta = await erp_client.post("/erp/orders/ord-1/denyCancellation", json=NEGAR)
    assert resposta.status_code == 204, resposta.text

    assert await _filtro(erp_client, "READY_FOR_PICKUP") == ["ord-1"]
    await _ate_concluido(erp_client, seed, oa_mock)
    assert await _filtro(erp_client, "CONCLUDED") == ["ord-1"]


async def test_app_pede_loja_avanca_erp_aceita_termina_cancelado(erp_client, seed, oa_mock):
    await _app_pede_cancelamento(erp_client, seed, oa_mock)
    oa_mock.post(f"{OA}/v1/orders/ord-1/acceptCancellation").mock(
        side_effect=_oa_passa_para("CANCELLED")
    )
    assert (await erp_client.post("/erp/orders/ord-1/acceptCancellation")).status_code == 204
    assert await _filtro(erp_client, "CANCELLED") == ["ord-1"]
