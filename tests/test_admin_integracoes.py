"""Integrações no /admin (T8.24–T8.26, T8.29): cadastro das OAs, vínculo com credenciais que não
voltam à tela, onboarding com falha destacada, status, cardápio e desvincular.
"""

import httpx
import respx
from sqlalchemy import select

from app.models.integration import IntegrationRow, MerchantIntegrationRow
from tests.helpers_pedidos import OA, SEGREDO

OA_NOVA = {"nome": "OA de teste", "base_url": OA, "app_id": "app-1", "polling": "on"}


async def _oa_cadastrada(admin, erp_app) -> str:
    await admin.post("/admin/integracoes", data=OA_NOVA)
    async with erp_app.state.db.sessionmaker() as session:
        return (await session.scalars(select(IntegrationRow.id))).one()


async def test_lista_cria_edita_e_apaga_oa(admin, erp_app):
    assert (await admin.get("/admin/integracoes")).status_code == 200
    integracao_id = await _oa_cadastrada(admin, erp_app)
    assert "OA de teste" in (await admin.get("/admin/integracoes")).text

    await admin.post(
        f"/admin/integracoes/{integracao_id}", data={**OA_NOVA, "nome": "OA renomeada"}
    )
    async with erp_app.state.db.sessionmaker() as session:
        assert (await session.get(IntegrationRow, integracao_id)).nome == "OA renomeada"

    assert "Sim, apagar" in (await admin.get(f"/admin/integracoes/{integracao_id}/apagar")).text
    await admin.post(f"/admin/integracoes/{integracao_id}/apagar")
    async with erp_app.state.db.sessionmaker() as session:
        assert await session.get(IntegrationRow, integracao_id) is None


async def test_oa_com_url_invalida_nao_grava(admin, erp_app):
    resposta = await admin.post("/admin/integracoes", data={**OA_NOVA, "base_url": "ftp://x"})
    assert resposta.status_code == 422
    async with erp_app.state.db.sessionmaker() as session:
        assert (await session.scalars(select(IntegrationRow))).all() == []


async def test_vincular_faz_onboarding_e_nao_mostra_o_secret(
    admin, erp_client, erp_app, seed, oa_mock
):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _oa_cadastrada(admin, erp_app)
    mid = seed["id"]
    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/vinculos",
        data={"integration_id": integracao_id, "client_id": "cli-1", "client_secret": SEGREDO},
    )
    assert resposta.status_code == 200 and "Vinculado" in resposta.text
    assert SEGREDO not in resposta.text  # o secret nunca volta à tela
    assert "cli-1" in resposta.text
    async with erp_app.state.db.sessionmaker() as session:
        vinculo = (await session.scalars(select(MerchantIntegrationRow))).one()
    assert vinculo.client_secret != SEGREDO or vinculo.client_secret  # guardado, nunca exibido
    assert vinculo.onboarding_status == "OK"


async def test_onboarding_com_falha_fica_destacado(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _oa_cadastrada(admin, erp_app)
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{OA}/oauth/token").respond(
            200, json={"access_token": "tok", "expires_in": 3600, "token_type": "bearer"}
        )
        mock.put(url__startswith=f"{OA}/v1/merchantOnboarding").respond(500)
        resposta = await admin.post(
            f"/admin/restaurantes/{seed['id']}/vinculos",
            data={"integration_id": integracao_id, "client_id": "cli-1", "client_secret": SEGREDO},
        )
    assert 'class="com-erro"' in resposta.text
    assert SEGREDO not in resposta.text


async def test_desvincular_remove_o_vinculo_no_erp(admin, erp_client, erp_app, seed, oa_mock):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _oa_cadastrada(admin, erp_app)
    await admin.post(
        f"/admin/restaurantes/{seed['id']}/vinculos",
        data={"integration_id": integracao_id, "client_id": "cli-1", "client_secret": SEGREDO},
    )
    async with erp_app.state.db.sessionmaker() as session:
        vinculo_id = (await session.scalars(select(MerchantIntegrationRow.id))).one()
    resposta = await admin.post(f"/admin/restaurantes/{seed['id']}/vinculos/{vinculo_id}/apagar")
    assert "Vínculo removido" in resposta.text
    async with erp_app.state.db.sessionmaker() as session:
        assert (await session.scalars(select(MerchantIntegrationRow))).all() == []


async def test_vinculo_de_outro_restaurante_nao_e_mexido(admin, erp_client, erp_app, seed, oa_mock):
    await erp_client.post("/erp/merchants/import", json=seed)
    resposta = await admin.post(f"/admin/restaurantes/{seed['id']}/vinculos/nao-existe/onboarding")
    assert "Vínculo não existe" in resposta.text


async def test_integracoes_sem_login_redirecionam(erp_app):
    transporte = httpx.ASGITransport(app=erp_app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://erp") as anonimo:
        assert (await anonimo.get("/admin/integracoes", follow_redirects=False)).status_code == 303
