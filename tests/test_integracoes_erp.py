"""API ERP de integrações, com a OA fora do ar: o cadastro funciona, o vínculo fica FALHOU e
consultável, o client_secret não aparece em nenhuma resposta e o catálogo continua gravando."""

import copy
import json
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parent.parent / "seed" / "restaurante_exemplo.json"
OA_FORA_DO_AR = "http://127.0.0.1:9"  # porta fechada: conexão recusada na hora
SEGREDO = "segredo-que-nao-pode-vazar"


@pytest.fixture
def seed() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


async def _integracao(client, base_url: str = OA_FORA_DO_AR) -> str:
    resposta = await client.post(
        "/erp/integrations",
        json={"nome": "OA de teste", "base_url": base_url, "app_id": "app-1"},
    )
    assert resposta.status_code == 201, resposta.text
    return resposta.json()["id"]


async def test_cadastro_de_integracao_cria_listar_e_ler(erp_client):
    criada = await erp_client.post(
        "/erp/integrations",
        json={"nome": "OA A", "base_url": "https://oa-a.test/", "app_id": "a"},
    )

    assert criada.status_code == 201
    corpo = criada.json()
    assert corpo["base_url"] == "https://oa-a.test"  # barra final removida
    assert (await erp_client.get(f"/erp/integrations/{corpo['id']}")).json() == corpo
    assert [i["id"] for i in (await erp_client.get("/erp/integrations")).json()] == [corpo["id"]]


async def test_url_invalida_da_integracao_e_recusada(erp_client):
    resposta = await erp_client.post(
        "/erp/integrations", json={"nome": "x", "base_url": "ftp://nada", "app_id": "a"}
    )

    assert resposta.status_code == 422


async def test_vinculo_com_oa_fora_fica_falhou_e_nao_vaza_o_segredo(erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _integracao(erp_client)

    resposta = await erp_client.post(
        f"/erp/merchants/{seed['id']}/integrations",
        json={"integration_id": integracao_id, "client_id": "cli-1", "client_secret": SEGREDO},
    )

    assert resposta.status_code == 201, resposta.text
    corpo = resposta.json()
    assert corpo["onboarding"]["status"] == "FALHOU"
    assert corpo["onboarding"]["erro"]
    assert corpo["oa_merchant_id"] is None
    vinculo_id = corpo["id"]
    lido = await erp_client.get(f"/erp/merchants/{seed['id']}/integrations/{vinculo_id}")
    listado = await erp_client.get(f"/erp/merchants/{seed['id']}/integrations")
    for resposta_api in (resposta, lido, listado):
        assert SEGREDO not in resposta_api.text


async def test_vinculo_repetido_retorna_409(erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _integracao(erp_client)
    corpo = {"integration_id": integracao_id, "client_id": "c", "client_secret": SEGREDO}
    await erp_client.post(f"/erp/merchants/{seed['id']}/integrations", json=corpo)

    assert (
        await erp_client.post(f"/erp/merchants/{seed['id']}/integrations", json=corpo)
    ).status_code == 409


async def test_vinculo_com_integracao_ou_merchant_inexistente_retorna_404(erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    corpo = {"integration_id": "nao-existe", "client_id": "c", "client_secret": SEGREDO}

    assert (
        await erp_client.post(f"/erp/merchants/{seed['id']}/integrations", json=corpo)
    ).status_code == 404
    integracao_id = await _integracao(erp_client)
    assert (
        await erp_client.post(
            "/erp/merchants/nao-existe/integrations",
            json={**corpo, "integration_id": integracao_id},
        )
    ).status_code == 404


async def test_alterar_cardapio_grava_mesmo_com_oa_fora(erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _integracao(erp_client)
    await erp_client.post(
        f"/erp/merchants/{seed['id']}/integrations",
        json={"integration_id": integracao_id, "client_id": "c", "client_secret": SEGREDO},
    )
    antes = (await erp_client.get(f"/erp/merchants/{seed['id']}")).json()["lastUpdate"]
    item = copy.deepcopy(seed["items"][0])
    item["name"] = "Gravado sem a OA"

    resposta = await erp_client.put(f"/erp/merchants/{seed['id']}/items/{item['id']}", json=item)

    assert resposta.status_code == 200, resposta.text
    depois = await erp_client.get(f"/erp/merchants/{seed['id']}")
    assert depois.json()["lastUpdate"] > antes
    assert any(i["name"] == "Gravado sem a OA" for i in depois.json()["items"])


async def test_desvincular_remove_o_vinculo_sem_chamar_a_oa(erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _integracao(erp_client)
    vinculo = (
        await erp_client.post(
            f"/erp/merchants/{seed['id']}/integrations",
            json={"integration_id": integracao_id, "client_id": "c", "client_secret": SEGREDO},
        )
    ).json()

    apagado = await erp_client.delete(f"/erp/merchants/{seed['id']}/integrations/{vinculo['id']}")

    assert apagado.status_code == 204
    assert (await erp_client.get(f"/erp/merchants/{seed['id']}/integrations")).json() == []


async def test_apagar_integracao_leva_os_vinculos(erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    integracao_id = await _integracao(erp_client)
    await erp_client.post(
        f"/erp/merchants/{seed['id']}/integrations",
        json={"integration_id": integracao_id, "client_id": "c", "client_secret": SEGREDO},
    )

    assert (await erp_client.delete(f"/erp/integrations/{integracao_id}")).status_code == 204
    assert (await erp_client.get(f"/erp/merchants/{seed['id']}/integrations")).json() == []
