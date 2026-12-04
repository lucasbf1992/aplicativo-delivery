"""E2E: ERP real ↔ mock OA real, no mesmo processo. O cliente HTTP do ERP e o do mock passam por
um roteador que entrega cada chamada ao app certo pelo host (`erp` ou `mock-oa`)."""

import copy
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from asgi_lifespan import LifespanManager

from app.core.config import Settings
from app.core.database import Base
from app.main import create_app
from mock_oa.config import MockSettings
from mock_oa.main import create_mock_app

SEED = Path(__file__).resolve().parent.parent / "seed" / "restaurante_exemplo.json"


class Roteador(httpx.AsyncBaseTransport):
    def __init__(self, rotas: dict[str, httpx.AsyncBaseTransport]) -> None:
        self.rotas = rotas

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self.rotas[request.url.host].handle_async_request(request)


@pytest.fixture
async def ambiente(tmp_path):
    erp = create_app(
        Settings(
            database_url=f"sqlite+aiosqlite:///{tmp_path}/erp.db",
            polling_enabled=False,
            public_base_url="http://erp",
        )
    )
    oa = create_mock_app(MockSettings(database_url=f"sqlite+aiosqlite:///{tmp_path}/oa.db"))
    async with LifespanManager(erp), LifespanManager(oa):
        await erp.state.db.create_all(Base)
        rotas = {
            "erp": httpx.ASGITransport(app=erp),
            "mock-oa": httpx.ASGITransport(app=oa),
        }
        http = httpx.AsyncClient(transport=Roteador(rotas))
        erp.state.http = http
        oa.state.http = http
        clientes = SimpleNamespace(
            erp=httpx.AsyncClient(transport=rotas["erp"], base_url="http://erp"),
            oa=httpx.AsyncClient(transport=rotas["mock-oa"], base_url="http://mock-oa"),
        )
        yield clientes
        await clientes.erp.aclose()
        await clientes.oa.aclose()
        await http.aclose()


@pytest.fixture
def seed() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


async def _preparar(amb, seed: dict) -> tuple[str, str]:
    """Importa o seed, registra a credencial na OA e cria a integração no ERP.
    Devolve (merchant_id, integration_id)."""
    mid = seed["id"]
    assert (await amb.erp.post("/erp/merchants/import", json=seed)).status_code == 200
    await amb.oa.post(
        "/mock/clientes",
        json={"client_id": "cli-1", "client_secret": "sec-1", "merchant_id": mid},
    )
    integracao = await amb.erp.post(
        "/erp/integrations",
        json={"nome": "OA de teste", "base_url": "http://mock-oa", "app_id": "app-1"},
    )
    return mid, integracao.json()["id"]


async def _vincular(amb, mid: str, integracao_id: str) -> dict:
    resposta = await amb.erp.post(
        f"/erp/merchants/{mid}/integrations",
        json={"integration_id": integracao_id, "client_id": "cli-1", "client_secret": "sec-1"},
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


async def test_onboarding_leva_a_chave_e_o_endereco_para_a_oa(ambiente, seed):
    mid, integracao_id = await _preparar(ambiente, seed)

    vinculo = await _vincular(ambiente, mid, integracao_id)

    assert vinculo["onboarding"]["status"] == "OK"
    assert vinculo["oa_merchant_id"].startswith("oa-")
    assert "client_secret" not in vinculo
    na_oa = (await ambiente.oa.get(f"/mock/merchants/{mid}")).json()
    assert na_oa["base_url"] == "http://erp/v1/merchant"
    assert na_oa["tem_api_key"] is True


async def test_edicao_do_cardapio_notifica_a_oa_que_relê_o_merchant(ambiente, seed):
    mid, integracao_id = await _preparar(ambiente, seed)
    vinculo = await _vincular(ambiente, mid, integracao_id)
    item = copy.deepcopy(seed["items"][0])
    item["name"] = "Item renomeado no ERP"

    resposta = await ambiente.erp.put(f"/erp/merchants/{mid}/items/{item['id']}", json=item)

    assert resposta.status_code == 200, resposta.text
    depois = (await ambiente.erp.get(f"/erp/merchants/{mid}")).json()
    na_oa = (await ambiente.oa.get(f"/mock/merchants/{mid}")).json()
    assert na_oa["ultimo_status"] == "SUCCESS"
    assert na_oa["ultimo_snapshot"] == depois  # a OA leu exatamente o que o ERP tem agora
    link = (await ambiente.erp.get(f"/erp/merchants/{mid}/integrations/{vinculo['id']}")).json()
    assert link["cardapio"]["status"] == "OK"


async def test_status_de_processamento_vem_da_oa(ambiente, seed):
    mid, integracao_id = await _preparar(ambiente, seed)
    vinculo = await _vincular(ambiente, mid, integracao_id)
    await ambiente.erp.put(
        f"/erp/merchants/{mid}/items/{seed['items'][0]['id']}", json=seed["items"][0]
    )

    resposta = await ambiente.erp.get(f"/erp/merchants/{mid}/integrations/{vinculo['id']}/status")

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["status"] == "SUCCESS"
    link = (await ambiente.erp.get(f"/erp/merchants/{mid}/integrations/{vinculo['id']}")).json()
    assert link["status_oa"]["status"] == "SUCCESS"


async def test_oa_sem_credencial_nao_bloqueia_a_gravacao_e_fica_consultavel(ambiente, seed):
    mid, integracao_id = await _preparar(ambiente, seed)
    vinculo = await _vincular(ambiente, mid, integracao_id)
    await ambiente.oa.delete("/mock/clientes/cli-1")  # a OA revoga a credencial
    item = copy.deepcopy(seed["items"][0])
    item["name"] = "Gravado mesmo com a OA fora"

    resposta = await ambiente.erp.put(f"/erp/merchants/{mid}/items/{item['id']}", json=item)

    assert resposta.status_code == 200, resposta.text
    lido = (await ambiente.erp.get(f"/erp/merchants/{mid}")).json()
    assert next(i for i in lido["items"] if i["id"] == item["id"])["name"] == item["name"]
    link = (await ambiente.erp.get(f"/erp/merchants/{mid}/integrations/{vinculo['id']}")).json()
    assert link["cardapio"]["status"] == "FALHOU"
    assert "401" in link["cardapio"]["erro"]

    status = await ambiente.erp.get(f"/erp/merchants/{mid}/integrations/{vinculo['id']}/status")
    assert status.status_code == 502


async def test_reenviar_cardapio_depois_de_corrigir_a_credencial(ambiente, seed):
    mid, integracao_id = await _preparar(ambiente, seed)
    vinculo = await _vincular(ambiente, mid, integracao_id)
    await ambiente.oa.delete("/mock/clientes/cli-1")
    await ambiente.erp.put(
        f"/erp/merchants/{mid}/items/{seed['items'][0]['id']}", json=seed["items"][0]
    )
    await ambiente.oa.post(
        "/mock/clientes",
        json={"client_id": "cli-1", "client_secret": "sec-1", "merchant_id": mid},
    )

    resposta = await ambiente.erp.post(
        f"/erp/merchants/{mid}/integrations/{vinculo['id']}/cardapio"
    )

    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["cardapio"]["status"] == "OK"
    assert resposta.json()["cardapio"]["erro"] is None


async def test_token_revogado_na_oa_e_renovado_sem_erro(ambiente, seed):
    mid, integracao_id = await _preparar(ambiente, seed)
    vinculo = await _vincular(ambiente, mid, integracao_id)
    await ambiente.oa.post("/mock/tokens/revogar")  # o token em cache do ERP deixa de valer
    await ambiente.erp.put(
        f"/erp/merchants/{mid}/items/{seed['items'][0]['id']}", json=seed["items"][0]
    )

    link = (await ambiente.erp.get(f"/erp/merchants/{mid}/integrations/{vinculo['id']}")).json()
    assert link["cardapio"]["status"] == "OK"
