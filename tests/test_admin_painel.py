"""Painel inicial do /admin (T8.27, T8.29): pedidos de hoje por status, vínculos com erro e
eventos sem ack, lidos do banco."""

import respx

from tests.helpers_pedidos import OA, SEGREDO
from tests.test_admin_pedidos import _webhook


async def test_painel_mostra_pedidos_de_hoje(admin, erp_client, seed, oa_mock):
    from tests.helpers_pedidos import _vinculo

    await _vinculo(erp_client, seed)
    await _webhook(erp_client, seed, "ev-painel-1", "CREATED")
    resposta = await admin.get("/admin")
    assert resposta.status_code == 200
    assert "Pedidos de hoje" in resposta.text
    assert "CREATED: 1" in resposta.text


async def test_painel_destaca_vinculo_com_falha(admin, erp_client, erp_app, seed):
    from app.services import integracao  # noqa: F401  (garante o módulo carregado)

    await erp_client.post("/erp/merchants/import", json=seed)
    await erp_client.post(
        "/erp/integrations", json={"nome": "OA", "base_url": OA, "app_id": "app-1"}
    )
    integracao_id = (await erp_client.get("/erp/integrations")).json()[0]["id"]
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{OA}/oauth/token").respond(
            200, json={"access_token": "tok", "expires_in": 3600, "token_type": "bearer"}
        )
        mock.put(url__startswith=f"{OA}/v1/merchantOnboarding").respond(500)
        await admin.post(
            f"/admin/restaurantes/{seed['id']}/vinculos",
            data={"integration_id": integracao_id, "client_id": "cli-1", "client_secret": SEGREDO},
        )
    resposta = await admin.get("/admin")
    assert "Vínculos com erro" in resposta.text
    assert seed["id"] in resposta.text
    assert SEGREDO not in resposta.text


async def test_painel_mostra_eventos_pendentes_de_ack(admin):
    resposta = await admin.get("/admin")
    assert "Eventos sem confirmação" in resposta.text
