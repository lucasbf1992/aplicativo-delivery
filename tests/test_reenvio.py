"""Reenvio de ações com falha (T5.8): backoff, sucesso depois de uma falha, esgotamento."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.models.pedido import AcaoPedidoRow
from app.services import acoes
from tests.helpers_pedidos import OA, PEDIDO_OA, _cabecalhos, _evento, _vinculo


async def _pedido(erp_client, seed, **dados):
    PEDIDO_OA.update(dados)
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-rnv")
    await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )


def _app(erp_client):
    return erp_client._transport.app


async def _linha(erp_client, acao: str) -> AcaoPedidoRow:
    async with _app(erp_client).state.db.sessionmaker() as session:
        return (
            await session.scalars(select(AcaoPedidoRow).where(AcaoPedidoRow.acao == acao))
        ).one()


async def _vencer_todas(erp_client) -> None:
    """Faz de conta que a hora da próxima tentativa já chegou."""
    async with _app(erp_client).state.db.sessionmaker() as session:
        await session.execute(
            update(AcaoPedidoRow).values(proxima_tentativa=datetime.now(UTC) - timedelta(seconds=1))
        )
        await session.commit()


async def _reenviar(erp_client) -> int:
    app = _app(erp_client)
    return await acoes.reenviar_pendentes(app.state.db.sessionmaker, app.state.http)


async def test_backoff_cresce_a_cada_falha():
    agora = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    assert acoes.proxima_tentativa(1, agora) - agora == timedelta(seconds=60)
    assert acoes.proxima_tentativa(2, agora) - agora == timedelta(seconds=120)


async def test_acao_falha_e_depois_e_reenviada_com_sucesso(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CREATED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").mock(
        side_effect=[
            _resposta(503),
            _resposta(204),
        ]
    )
    await erp_client.post("/erp/orders/ord-1/confirm")
    assert (await _linha(erp_client, "confirm")).estado == "PENDENTE"

    await _vencer_todas(erp_client)
    tentadas = await _reenviar(erp_client)

    assert tentadas == 1 and rota.call_count == 2
    linha = await _linha(erp_client, "confirm")
    assert (linha.estado, linha.tentativas) == ("OK", 2)


async def test_depois_de_cinco_tentativas_fica_esgotada(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(503)
    await erp_client.post("/erp/orders/ord-1/confirm")  # tentativa 1

    for _ in range(acoes.MAX_TENTATIVAS - 1):
        await _vencer_todas(erp_client)
        await _reenviar(erp_client)

    linha = await _linha(erp_client, "confirm")
    assert (linha.estado, linha.tentativas, linha.proxima_tentativa) == (
        "ESGOTADA",
        acoes.MAX_TENTATIVAS,
        None,
    )
    await _vencer_todas(erp_client)
    assert await _reenviar(erp_client) == 0  # esgotada não volta à fila


async def test_recusa_da_oa_nao_entra_na_fila(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CREATED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(
        422, json={"title": "Pedido cancelado", "status": 422}
    )
    await erp_client.post("/erp/orders/ord-1/confirm")

    await _vencer_todas(erp_client)
    assert await _reenviar(erp_client) == 0
    assert (await _linha(erp_client, "confirm")).estado == "RECUSADA"


async def test_tracking_pendente_reenvia_com_o_mesmo_corpo(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CONFIRMED", sendTracking=True)
    corpo = {
        "deliveryTrackingInfo": {
            "event": {"type": "ORDER_PICKED", "datetime": "2026-12-07T12:00:00Z"}
        }
    }
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/tracking").mock(
        side_effect=[_resposta(503), _resposta(202)]
    )
    await erp_client.post("/erp/orders/ord-1/tracking", json=corpo)

    await _vencer_todas(erp_client)
    await _reenviar(erp_client)

    assert rota.call_count == 2
    assert rota.calls[1].request.content == rota.calls[0].request.content
    assert (await _linha(erp_client, "tracking")).estado == "OK"


async def test_validate_code_nunca_entra_na_fila(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, type="DELIVERY", lastEvent="DISPATCHED")
    oa_mock.post(f"{OA}/v1/orders/ord-1/validateCode").respond(503)
    await erp_client.post("/erp/orders/ord-1/validateCode?deliveryCode=1234")

    assert (await _linha(erp_client, "validateCode")).estado == "ERRO"
    await _vencer_todas(erp_client)
    assert await _reenviar(erp_client) == 0


def _resposta(status: int):
    import httpx

    return httpx.Response(status, json={"title": "t"} if status >= 400 else None)


async def test_acao_substituida_antes_do_reenvio_nao_e_enviada(erp_client, seed, oa_mock):
    await _pedido(erp_client, seed, lastEvent="CREATED")
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").mock(side_effect=[_resposta(503)])
    await erp_client.post("/erp/orders/ord-1/confirm")
    antiga = await _linha(erp_client, "confirm")
    assert antiga.estado == "PENDENTE"

    # Ação manual chega depois de o reenvio ter escolhido a linha antiga, mas antes de enviá-la.
    await acoes._encerrar_pendentes(_app(erp_client).state.db.sessionmaker, "ord-1")
    app = _app(erp_client)
    resultado = await acoes.enviar(
        app.state.db.sessionmaker, app.state.http, antiga.id, "ord-1", "confirm"
    )

    assert resultado == "SUBSTITUIDA"
    assert rota.call_count == 1
    assert (await _linha(erp_client, "confirm")).estado == "SUBSTITUIDA"
