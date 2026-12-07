"""Máquina de estados do ERP e log de ações (order_actions): transição inválida não chega à OA."""

import pytest
from sqlalchemy import select

from app.models.pedido import AcaoPedidoRow
from app.services import maquina_pedido
from app.services.maquina_pedido import TransicaoInvalida
from tests.helpers_pedidos import OA, PEDIDO_OA, _cabecalhos, _evento, _vinculo

CASOS_VALIDOS = [
    ("confirm", {"lastEvent": "CREATED"}),
    ("preparing", {"lastEvent": "CONFIRMED", "sendPreparing": True}),
    ("readyForPickup", {"lastEvent": "CONFIRMED", "type": "TAKEOUT"}),
    ("dispatch", {"lastEvent": "READY_FOR_PICKUP", "type": "DELIVERY"}),
    ("pickedUp", {"lastEvent": "READY_FOR_PICKUP", "type": "TAKEOUT", "sendPickedUp": True}),
    ("delivered", {"lastEvent": "DISPATCHED", "type": "DELIVERY", "sendDelivered": True}),
    ("requestCancellation", {"lastEvent": "CONFIRMED"}),
    ("acceptCancellation", {"lastEvent": "ORDER_CANCELLATION_REQUEST"}),
    ("denyCancellation", {"lastEvent": "ORDER_CANCELLATION_REQUEST"}),
]


@pytest.mark.parametrize("acao,dados", CASOS_VALIDOS)
def test_acao_vale_no_status_e_tipo_certos(acao, dados):
    assert maquina_pedido.verificar(acao, dados) is False


@pytest.mark.parametrize(
    "acao,dados",
    [
        ("confirm", {"lastEvent": "CONFIRMED"}),  # já confirmado: idempotente, não é inválido
        ("preparing", {"lastEvent": "CONFIRMED", "sendPreparing": False}),
        ("dispatch", {"lastEvent": "CONFIRMED", "type": "TAKEOUT"}),
        ("delivered", {"lastEvent": "CONFIRMED", "type": "DELIVERY", "sendDelivered": True}),
        ("requestCancellation", {"lastEvent": "CONCLUDED"}),
        ("acceptCancellation", {"lastEvent": "CONFIRMED"}),
    ],
)
def test_acao_fora_do_status_ou_tipo_levanta(acao, dados):
    if acao == "confirm":
        assert maquina_pedido.verificar(acao, dados) is True
        return
    with pytest.raises(TransicaoInvalida):
        maquina_pedido.verificar(acao, dados)


def test_repetir_acao_ja_feita_e_idempotente():
    assert maquina_pedido.verificar("confirm", {"lastEvent": "CONFIRMED"}) is True


async def _pedido_no_erp(erp_client, seed, oa_mock, status="CREATED", tipo="DELIVERY"):
    PEDIDO_OA.update({"lastEvent": status, "type": tipo})
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-acao")
    await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )


async def _linhas(erp_client) -> list[AcaoPedidoRow]:
    app = erp_client._transport.app
    async with app.state.db.sessionmaker() as session:
        return list((await session.scalars(select(AcaoPedidoRow))).all())


async def test_transicao_invalida_nao_chama_a_oa(erp_client, seed, oa_mock):
    await _pedido_no_erp(erp_client, seed, oa_mock, status="READY_FOR_PICKUP", tipo="TAKEOUT")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/dispatch").respond(204)

    resposta = await erp_client.post("/erp/orders/ord-1/dispatch")

    assert resposta.status_code == 422
    assert "DELIVERY" in resposta.json()["detail"]
    assert not rota.called
    assert await _linhas(erp_client) == []  # nem registra: nunca saiu do ERP


async def test_repetida_e_idempotente_sem_chamar_a_oa(erp_client, seed, oa_mock):
    await _pedido_no_erp(erp_client, seed, oa_mock, status="CONFIRMED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(204)

    resposta = await erp_client.post("/erp/orders/ord-1/confirm")

    assert resposta.status_code == 204
    assert not rota.called


async def test_acao_aceita_fica_registrada_como_ok(erp_client, seed, oa_mock):
    await _pedido_no_erp(erp_client, seed, oa_mock, status="CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(204)

    resposta = await erp_client.post("/erp/orders/ord-1/confirm")

    assert resposta.status_code == 204
    [linha] = await _linhas(erp_client)
    assert (linha.acao, linha.estado, linha.tentativas) == ("confirm", "OK", 1)


async def test_recusa_da_oa_fica_registrada_e_nao_se_repete(erp_client, seed, oa_mock):
    await _pedido_no_erp(erp_client, seed, oa_mock, status="CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(
        422, json={"title": "Pedido cancelado", "status": 422}
    )

    resposta = await erp_client.post("/erp/orders/ord-1/confirm")

    assert resposta.status_code == 422
    assert "Pedido cancelado" in resposta.json()["detail"]
    [linha] = await _linhas(erp_client)
    assert (linha.estado, linha.status_http) == ("RECUSADA", 422)
    assert linha.proxima_tentativa is None


async def test_oa_fora_do_ar_deixa_acao_pendente_com_backoff(erp_client, seed, oa_mock):
    await _pedido_no_erp(erp_client, seed, oa_mock, status="CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(503)

    resposta = await erp_client.post("/erp/orders/ord-1/confirm")

    assert resposta.status_code == 202
    [linha] = await _linhas(erp_client)
    assert (linha.estado, linha.tentativas, linha.status_http) == ("PENDENTE", 1, 503)
    assert linha.proxima_tentativa is not None


def test_andamento_ignora_eventos_de_cancelamento():
    assert maquina_pedido.andamento_de("CONFIRMED", ["CREATED", "CONFIRMED"]) == "CONFIRMED"
    assert (
        maquina_pedido.andamento_de(
            "CANCELLED_DENIED", ["CREATED", "CONFIRMED", "CANCELLED_DENIED"]
        )
        == "CONFIRMED"
    )
    assert (
        maquina_pedido.andamento_de("CANCELLED", ["CREATED", "CONFIRMED", "CANCELLED"])
        == "CANCELLED"
    )
    assert maquina_pedido.andamento_de("ORDER_CANCELLATION_REQUEST", ["CREATED"]) == "CREATED"


def test_negado_nao_bloqueia_as_acoes_seguintes():
    dados = {"lastEvent": "CANCELLED_DENIED", "type": "DELIVERY", "sendDelivered": True}
    assert maquina_pedido.verificar("dispatch", dados, "READY_FOR_PICKUP") is False


def test_cancelamento_pendente_sobrevive_ao_avanco_da_loja():
    tipos = ["CREATED", "CONFIRMED", "ORDER_CANCELLATION_REQUEST", "READY_FOR_PICKUP"]
    cancelamento = maquina_pedido.cancelamento_de("READY_FOR_PICKUP", tipos)
    assert cancelamento == "ORDER_CANCELLATION_REQUEST"
    dados = {"lastEvent": "READY_FOR_PICKUP"}
    for acao in ("acceptCancellation", "denyCancellation"):
        assert maquina_pedido.verificar(acao, dados, "READY_FOR_PICKUP", cancelamento) is False


def test_cancelamento_negado_nao_pode_ser_pedido_de_novo_depois_de_avancar():
    tipos = ["CONFIRMED", "CANCELLED_DENIED", "READY_FOR_PICKUP"]
    cancelamento = maquina_pedido.cancelamento_de("READY_FOR_PICKUP", tipos)
    assert cancelamento == "CANCELLED_DENIED"
    with pytest.raises(TransicaoInvalida, match="negado"):
        maquina_pedido.verificar(
            "requestCancellation",
            {"lastEvent": "READY_FOR_PICKUP"},
            "READY_FOR_PICKUP",
            cancelamento,
        )


def test_sem_andamento_gravado_o_status_nao_vira_cancelamento():
    assert (
        maquina_pedido.andamento_de("ORDER_CANCELLATION_REQUEST", ["ORDER_CANCELLATION_REQUEST"])
        is None
    )
