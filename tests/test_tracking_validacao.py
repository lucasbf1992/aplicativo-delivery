"""tracking e validateCode (ERP → OA). A OA real não tem essas rotas: testes com a OA simulada."""

import json

from sqlalchemy import select

from app.models.pedido import AcaoPedidoRow
from tests.helpers_pedidos import OA, PEDIDO_OA, _cabecalhos, _evento, _vinculo

CORPO_TRACKING = {
    "deliveryTrackingInfo": {
        "event": {"type": "DELIVERY_ONGOING", "datetime": "2026-12-07T12:00:00Z"},
    }
}


async def _pedido(erp_client, seed, **dados):
    PEDIDO_OA.update(dados)
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-trk")
    await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )


async def _linhas(erp_client):
    app = erp_client._transport.app
    async with app.state.db.sessionmaker() as session:
        return list((await session.scalars(select(AcaoPedidoRow))).all())


async def test_tracking_sem_sendtracking_nao_chega_a_oa(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/tracking").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/tracking", json=CORPO_TRACKING)

    assert resposta.status_code == 422
    assert "sendTracking" in resposta.json()["detail"]
    assert not rota.called


async def test_tracking_envia_o_corpo_e_registra(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED", sendTracking=True)
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/tracking").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/tracking", json=CORPO_TRACKING)

    assert resposta.status_code == 202
    enviado = json.loads(rota.calls.last.request.content)
    assert enviado["deliveryTrackingInfo"]["event"]["type"] == "DELIVERY_ONGOING"
    [linha] = await _linhas(erp_client)
    assert (linha.acao, linha.estado, linha.corpo is not None) == ("tracking", "OK", True)


async def test_tracking_corpo_invalido_retorna_422(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED", sendTracking=True)
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/tracking").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/tracking", json={"outro": 1})

    assert resposta.status_code == 422
    assert not rota.called


async def test_tracking_oa_fora_fica_pendente_para_reenvio(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED", sendTracking=True)
    oa_mock.post(f"{OA}/v1/orders/ord-1/tracking").respond(503)

    resposta = await erp_client.post("/erp/orders/ord-1/tracking", json=CORPO_TRACKING)

    assert resposta.status_code == 202
    [linha] = await _linhas(erp_client)
    assert (linha.estado, linha.corpo["deliveryTrackingInfo"]["event"]["type"]) == (
        "PENDENTE",
        "DELIVERY_ONGOING",
    )


async def test_validate_code_codigo_valido(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, type="DELIVERY", lastEvent="DISPATCHED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/validateCode").respond(200)

    resposta = await erp_client.post("/erp/orders/ord-1/validateCode?deliveryCode=1234")

    assert resposta.status_code == 200
    assert resposta.json() == {"valido": True}
    assert rota.calls.last.request.url.params["deliveryCode"] == "1234"


async def test_validate_code_codigo_invalido_devolve_o_motivo(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, type="DELIVERY", lastEvent="DISPATCHED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/validateCode").respond(
        400, json={"title": "Código de entrega inválido", "status": 400}
    )

    resposta = await erp_client.post("/erp/orders/ord-1/validateCode?deliveryCode=0000")

    assert resposta.json() == {"valido": False, "motivo": "Código de entrega inválido"}


async def test_validate_code_so_para_delivery(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, type="TAKEOUT", lastEvent="READY_FOR_PICKUP")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/validateCode").respond(200)

    resposta = await erp_client.post("/erp/orders/ord-1/validateCode?deliveryCode=1234")

    assert resposta.status_code == 422
    assert not rota.called


async def test_validate_code_oa_fora_retorna_502_sem_reenvio(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, type="DELIVERY", lastEvent="DISPATCHED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/validateCode").respond(503)

    resposta = await erp_client.post("/erp/orders/ord-1/validateCode?deliveryCode=1234")

    assert resposta.status_code == 502
    assert await _linhas(erp_client) != []  # registrado, mas não entra na fila de reenvio
