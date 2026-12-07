"""Webhook POST /v1/newEvent do ERP: assinatura HMAC, dedupe por eventId e busca do pedido."""

import json

import httpx

from tests.helpers_pedidos import (
    OA,
    PEDIDO_OA,
    _cabecalhos,
    _evento,
    _evento_json,
    _outra_loja,
    _vinculo,
    _vinculo_id,
)


async def test_evento_assinado_grava_uma_vez_e_busca_o_pedido(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    corpo = _evento()
    cabecalhos = _cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]}

    primeiro = await erp_client.post("/v1/newEvent", content=corpo, headers=cabecalhos)
    repetido = await erp_client.post("/v1/newEvent", content=corpo, headers=cabecalhos)

    assert primeiro.status_code == 200 and repetido.status_code == 200
    pedido_calls = [c for c in oa_mock.calls if c.request.url.path == "/v1/orders/ord-1"]
    assert len(pedido_calls) == 1


async def test_assinatura_errada_recebe_401_e_nada_e_gravado(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-2")
    cabecalhos = _cabecalhos(corpo, assinatura="00") | {"X-App-MerchantId": seed["id"]}

    resposta = await erp_client.post("/v1/newEvent", content=corpo, headers=cabecalhos)

    assert resposta.status_code == 401
    assert not [c for c in oa_mock.calls if c.request.url.path == "/v1/orders/ord-1"]


async def test_merchant_desconhecido_recebe_401(erp_client, oa_mock):
    corpo = _evento("ev-3")
    cabecalhos = _cabecalhos(corpo) | {"X-App-MerchantId": "nao-existe"}

    resposta = await erp_client.post("/v1/newEvent", content=corpo, headers=cabecalhos)

    assert resposta.status_code == 401


async def test_listar_e_ler_pedido_recebido(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-9")
    await erp_client.post(
        "/v1/newEvent", content=corpo, headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]}
    )

    lista = await erp_client.get("/erp/orders")
    detalhe = await erp_client.get("/erp/orders/ord-1")
    ausente = await erp_client.get("/erp/orders/nao-existe")

    assert lista.status_code == 200 and [p["id"] for p in lista.json()["itens"]] == ["ord-1"]
    assert detalhe.json()["dados"]["displayId"] == "1"
    assert ausente.status_code == 404


async def test_acao_no_pedido_vai_para_a_oa(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-10")
    await erp_client.post(
        "/v1/newEvent", content=corpo, headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]}
    )
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(202)

    resposta = await erp_client.post("/erp/orders/ord-1/confirm")

    assert resposta.status_code == 204
    assert rota.called


async def test_oa_recusa_acao_e_erp_mostra_o_motivo(erp_client, seed, oa_mock):
    PEDIDO_OA["lastEvent"] = "CONFIRMED"
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-11")
    await erp_client.post(
        "/v1/newEvent", content=corpo, headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]}
    )
    rota = oa_mock.post(f"{OA}/v1/orders/ord-1/dispatch").respond(
        422, json={"title": "Pedido já despachado", "status": 422}
    )

    resposta = await erp_client.post("/erp/orders/ord-1/dispatch")

    assert resposta.status_code == 422
    assert "Pedido já despachado" in resposta.json()["detail"]
    assert rota.called


async def test_polling_grava_uma_vez_e_faz_ack_depois(erp_client, seed, oa_mock):
    from app.services import pedidos

    await _vinculo(erp_client, seed)
    app = erp_client._transport.app
    oa_mock.get(f"{OA}/v1/events:polling").respond(
        200, json=[_evento_json("ev-p1"), _evento_json("ev-p2")]
    )
    ack = oa_mock.post(f"{OA}/v1/events/acknowledgment").respond(204)

    vinculo_id = await _vinculo_id(app, seed)
    primeiro = await pedidos.consultar_polling(
        app.state.db.sessionmaker, app.state.http, vinculo_id
    )
    assert primeiro == 2
    assert ack.call_count == 1
    ids_ack = [item["id"] for item in json.loads(ack.calls.last.request.content)]
    assert ids_ack == ["ev-p1", "ev-p2"]

    # Mesmo evento de novo pelo polling: não grava de novo, mas o ack segue.
    oa_mock.get(f"{OA}/v1/events:polling").respond(200, json=[_evento_json("ev-p1")])
    segundo = await pedidos.consultar_polling(app.state.db.sessionmaker, app.state.http, vinculo_id)
    pedido_calls = [c for c in oa_mock.calls if c.request.url.path == "/v1/orders/ord-1"]
    assert segundo == 0
    assert len(pedido_calls) == 2  # uma busca por evento novo (ev-p1 e ev-p2); o repetido não busca


async def test_polling_vazio_204_nao_faz_ack(erp_client, seed, oa_mock):
    from app.services import pedidos

    await _vinculo(erp_client, seed)
    app = erp_client._transport.app
    oa_mock.get(f"{OA}/v1/events:polling").respond(204)
    ack = oa_mock.post(f"{OA}/v1/events/acknowledgment").respond(204)

    vinculo_id = await _vinculo_id(app, seed)
    await pedidos.consultar_polling(app.state.db.sessionmaker, app.state.http, vinculo_id)

    assert not ack.called


async def test_polling_duas_lojas_na_mesma_oa_nao_mistura_pedidos(erp_client, seed, oa_mock):
    """Hub: uma credencial, duas lojas. Cada vínculo recebe só os eventos da sua loja."""
    from sqlalchemy import select

    from app.models.integration import MerchantIntegrationRow
    from app.services import pedidos

    loja_b = _outra_loja(seed)
    await _vinculo(erp_client, seed)
    await _vinculo(erp_client, loja_b)
    app = erp_client._transport.app
    async with app.state.db.sessionmaker() as session:
        vinculos = {
            linha.merchant_id: linha.id
            for linha in (await session.scalars(select(MerchantIntegrationRow))).all()
        }

    eventos_por_loja = {
        seed["id"]: [_evento_json("ev-a1", "ord-a1")],
        loja_b["id"]: [_evento_json("ev-b1", "ord-b1")],
    }

    def polling(request: httpx.Request) -> httpx.Response:
        loja = request.headers["x-polling-merchants"]
        return httpx.Response(200, json=eventos_por_loja[loja])

    oa_mock.get(f"{OA}/v1/events:polling").mock(side_effect=polling)
    oa_mock.get(f"{OA}/v1/orders/ord-a1").respond(200, json={"id": "ord-a1"})
    oa_mock.get(f"{OA}/v1/orders/ord-b1").respond(200, json={"id": "ord-b1"})
    ack = oa_mock.post(f"{OA}/v1/events/acknowledgment").respond(204)

    await pedidos.consultar_polling(app.state.db.sessionmaker, app.state.http, vinculos[seed["id"]])
    await pedidos.consultar_polling(
        app.state.db.sessionmaker, app.state.http, vinculos[loja_b["id"]]
    )

    lojas = {
        p["id"]: p["vinculo_id"] for p in (await erp_client.get("/erp/orders")).json()["itens"]
    }
    assert lojas == {"ord-a1": vinculos[seed["id"]], "ord-b1": vinculos[loja_b["id"]]}
    acks = [json.loads(c.request.content) for c in ack.calls]
    assert [[item["id"] for item in lote] for lote in acks] == [["ev-a1"], ["ev-b1"]]
