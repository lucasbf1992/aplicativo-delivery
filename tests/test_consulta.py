"""Consulta (Fase 6): filtros e paginação de pedidos, eventos por pedido, eventos pendentes."""

import json

import pytest

from app.integrations.oa_client import OAErro
from app.services import pedidos
from tests.helpers_pedidos import (
    OA,
    _cabecalhos,
    _evento,
    _evento_json,
    _outra_loja,
    _vinculo,
    _vinculo_id,
)


def _pedido_json(order_id: str, tipo: str, status: str, criado: str) -> dict:
    return {
        "id": order_id,
        "displayId": order_id[-4:],
        "type": tipo,
        "lastEvent": status,
        "createdAt": criado,
    }


async def _duas_lojas(erp_client, seed, oa_mock):
    """Duas lojas, cada uma com um pedido por webhook: ord-1 (DELIVERY) e ord-2 (TAKEOUT)."""
    loja_b = _outra_loja(seed)
    await _vinculo(erp_client, seed)
    await _vinculo(erp_client, loja_b)
    oa_mock.get(f"{OA}/v1/orders/ord-1").respond(
        200, json=_pedido_json("ord-1", "DELIVERY", "CONFIRMED", "2026-12-07T10:00:00Z")
    )
    oa_mock.get(f"{OA}/v1/orders/ord-2").respond(
        200, json=_pedido_json("ord-2", "TAKEOUT", "CREATED", "2026-12-07T12:00:00Z")
    )
    for event_id, order_id, merchant in [
        ("ev-x1", "ord-1", seed["id"]),
        ("ev-x2", "ord-2", loja_b["id"]),
    ]:
        corpo = _evento(event_id).replace(b'"ord-1"', f'"{order_id}"'.encode())
        resposta = await erp_client.post(
            "/v1/newEvent",
            content=corpo,
            headers=_cabecalhos(corpo) | {"X-App-MerchantId": merchant},
        )
        assert resposta.status_code == 200, resposta.text
    return loja_b


async def test_filtra_por_loja_status_tipo_e_periodo(erp_client, seed, oa_mock):
    loja_b = await _duas_lojas(erp_client, seed, oa_mock)

    por_loja = (await erp_client.get("/erp/orders", params={"merchant_id": loja_b["id"]})).json()
    por_status = (await erp_client.get("/erp/orders", params={"status": "CONFIRMED"})).json()
    por_tipo = (await erp_client.get("/erp/orders", params={"tipo": "TAKEOUT"})).json()
    por_periodo = (
        await erp_client.get(
            "/erp/orders", params={"de": "2026-12-07T11:00:00Z", "ate": "2026-12-07T23:00:00Z"}
        )
    ).json()

    assert [p["id"] for p in por_loja["itens"]] == ["ord-2"]
    assert [p["id"] for p in por_status["itens"]] == ["ord-1"]
    assert [p["id"] for p in por_tipo["itens"]] == ["ord-2"]
    assert [p["id"] for p in por_periodo["itens"]] == ["ord-2"]


async def test_paginacao_informa_total_e_pagina(erp_client, seed, oa_mock):
    await _duas_lojas(erp_client, seed, oa_mock)

    primeira = (await erp_client.get("/erp/orders", params={"limit": 1, "offset": 0})).json()
    segunda = (await erp_client.get("/erp/orders", params={"limit": 1, "offset": 1})).json()

    assert primeira["total"] == 2 and segunda["total"] == 2
    assert len(primeira["itens"]) == 1 and len(segunda["itens"]) == 1
    assert primeira["itens"][0]["id"] != segunda["itens"][0]["id"]


async def test_limite_invalido_retorna_422(erp_client):
    assert (await erp_client.get("/erp/orders", params={"limit": 0})).status_code == 422


async def test_eventos_de_um_pedido_mostram_origem(erp_client, seed, oa_mock):
    await _duas_lojas(erp_client, seed, oa_mock)

    eventos = (await erp_client.get("/erp/orders/ord-1/events")).json()

    assert [(e["event_id"], e["origem"], e["ack_em"]) for e in eventos] == [
        ("ev-x1", "WEBHOOK", None)
    ]


async def test_evento_sem_ack_aparece_como_pendente(erp_client, seed, oa_mock):
    """Polling grava o evento e o ack falha: o evento fica pendente e aparece em /erp/events."""
    await _vinculo(erp_client, seed)
    app = erp_client._transport.app
    vid = await _vinculo_id(app, seed)
    oa_mock.get(f"{OA}/v1/events:polling").respond(200, json=[_evento_json("ev-pend")])
    oa_mock.get(f"{OA}/v1/orders/ord-1").respond(
        200, json=_pedido_json("ord-1", "DELIVERY", "CREATED", "2026-12-07T10:00:00Z")
    )
    oa_mock.post(f"{OA}/v1/events/acknowledgment").respond(503)

    with pytest.raises(OAErro):
        await pedidos.consultar_polling(app.state.db.sessionmaker, app.state.http, vid)

    pendentes = (await erp_client.get("/erp/events", params={"pendentes": "true"})).json()
    assert [e["event_id"] for e in pendentes["itens"]] == ["ev-pend"]
    assert pendentes["itens"][0]["ack_em"] is None


async def test_evento_com_ack_nao_e_pendente(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    app = erp_client._transport.app
    vid = await _vinculo_id(app, seed)
    oa_mock.get(f"{OA}/v1/events:polling").respond(200, json=[_evento_json("ev-ok")])
    oa_mock.get(f"{OA}/v1/orders/ord-1").respond(
        200, json=_pedido_json("ord-1", "DELIVERY", "CREATED", "2026-12-07T10:00:00Z")
    )
    oa_mock.post(f"{OA}/v1/events/acknowledgment").respond(204)

    await pedidos.consultar_polling(app.state.db.sessionmaker, app.state.http, vid)

    pendentes = (await erp_client.get("/erp/events", params={"pendentes": "true"})).json()
    todos = (await erp_client.get("/erp/events")).json()
    assert pendentes["itens"] == [] and todos["total"] == 1
    assert todos["itens"][0]["ack_em"] is not None


async def test_evento_de_outro_vinculo_nao_aparece_no_pedido(erp_client, seed, oa_mock):
    await _duas_lojas(erp_client, seed, oa_mock)
    assert (await erp_client.get("/erp/orders/ord-2/events")).json()[0]["event_id"] == "ev-x2"


async def test_evento_invalido_nao_trava_o_polling(erp_client, seed, oa_mock):
    """Evento que não valida fica de fora, sem ack; o válido do lote é gravado e confirmado."""
    await _vinculo(erp_client, seed)
    app = erp_client._transport.app
    vid = await _vinculo_id(app, seed)
    ruim = {"eventId": "ev-ruim", "eventType": "CREATED"}  # faltam orderId e orderURL
    oa_mock.get(f"{OA}/v1/events:polling").respond(200, json=[ruim, _evento_json("ev-bom")])
    oa_mock.get(f"{OA}/v1/orders/ord-1").respond(
        200, json=_pedido_json("ord-1", "DELIVERY", "CREATED", "2026-12-07T10:00:00Z")
    )
    ack = oa_mock.post(f"{OA}/v1/events/acknowledgment").respond(204)

    novos = await pedidos.consultar_polling(app.state.db.sessionmaker, app.state.http, vid)

    assert novos == 1
    assert [e["event_id"] for e in (await erp_client.get("/erp/orders/ord-1/events")).json()] == [
        "ev-bom"
    ]
    enviados = [item["id"] for lote in ack.calls for item in json.loads(lote.request.content)]
    assert enviados == ["ev-bom"]


async def test_recusa_da_oa_mostra_so_o_titulo(erp_client, seed, oa_mock):
    await _vinculo(erp_client, seed)
    corpo = _evento("ev-titulo")
    await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )
    oa_mock.post(f"{OA}/v1/orders/ord-1/confirm").respond(
        422, json={"title": "Pedido em outro estado", "status": 422, "extra": "x"}
    )

    resposta = await erp_client.post("/erp/orders/ord-1/confirm")

    detalhe = resposta.json()["detail"]
    assert detalhe.endswith("Pedido em outro estado")
    assert "{" not in detalhe and "status" not in detalhe
