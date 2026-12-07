"""Cancelamento nos dois sentidos (ERP → OA): pedir, aceitar e negar, com a regra de status."""

import json

from tests.helpers_pedidos import OA, PEDIDO_OA, _cabecalhos, _evento, _vinculo

PEDIR = {"reason": "Cozinha sem insumo", "code": "UNAVAILABLE_ITEM", "mode": "MANUAL"}
NEGAR = {"reason": "Já saiu", "code": "OUT_FOR_DELIVERY"}


async def _pedido(erp_client, seed, **dados):
    PEDIDO_OA.update(dados)
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-canc")
    await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )


async def test_pedir_cancelamento_envia_o_corpo_a_oa(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/requestCancellation").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/requestCancellation", json=PEDIR)

    assert resposta.status_code == 204
    assert json.loads(rota.calls.last.request.content) == PEDIR


async def test_pedir_cancelamento_de_pedido_concluido_nao_chega_a_oa(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONCLUDED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/requestCancellation").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/requestCancellation", json=PEDIR)

    assert resposta.status_code == 422
    assert not rota.called


async def test_pedir_cancelamento_repetido_e_idempotente(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CANCELLATION_REQUESTED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/requestCancellation").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/requestCancellation", json=PEDIR)

    assert resposta.status_code == 204
    assert not rota.called


async def test_aceitar_so_quando_o_cliente_pediu(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/acceptCancellation").respond(204)

    resposta = await erp_client.post("/erp/orders/ord-1/acceptCancellation")

    assert resposta.status_code == 422
    assert not rota.called


async def test_negar_cancelamento_pedido_pelo_cliente(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="ORDER_CANCELLATION_REQUEST")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/denyCancellation").respond(204)

    resposta = await erp_client.post("/erp/orders/ord-1/denyCancellation", json=NEGAR)

    assert resposta.status_code == 204
    assert json.loads(rota.calls.last.request.content) == NEGAR


async def test_corpo_de_cancelamento_invalido_retorna_422(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/requestCancellation").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/requestCancellation", json={"reason": "x"})

    assert resposta.status_code == 422
    assert not rota.called
