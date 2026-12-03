"""Fase 2: catálogo persistido, CRUD ERP, GET /v1/merchant, importação idempotente e CLI."""

import asyncio
import copy
import importlib.util
import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.database import Base, Database
from app.models.catalog import (
    AvailabilityRow,
    CategoryRow,
    ItemOfferRow,
    ItemRow,
    MenuRow,
    OptionGroupRow,
    OptionRow,
)
from app.models.merchant import MerchantRow, ServiceHoursRow, ServiceRow
from app.schemas.opendelivery import merchant as od

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "seed" / "restaurante_exemplo.json"
TABELAS = [
    MerchantRow,
    ServiceRow,
    ServiceHoursRow,
    MenuRow,
    CategoryRow,
    ItemRow,
    ItemOfferRow,
    OptionGroupRow,
    OptionRow,
    AvailabilityRow,
]


@pytest.fixture
def seed() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


async def _contagens(app) -> dict[str, int]:
    async with app.state.db.sessionmaker() as session:
        return {
            t.__tablename__: await session.scalar(select(func.count()).select_from(t))
            for t in TABELAS
        }


async def _importar(client, doc: dict):
    return await client.post("/erp/merchants/import", json=doc)


async def _get_merchant(client, chave: str):
    return await client.get("/v1/merchant", headers={"X-API-KEY": chave})


# ---------------------------------------------------------------- importação e round-trip


async def test_importar_seed_e_ler_de_volta_igual_ao_arquivo(erp_client, seed):
    resposta = await _importar(erp_client, seed)
    assert resposta.status_code == 200, resposta.text
    assert resposta.json()["criado"] is True
    chave = resposta.json()["apiKey"]

    lido = await _get_merchant(erp_client, chave)

    assert lido.status_code == 200
    assert lido.json() == seed
    od.Merchant.model_validate(lido.json())  # a resposta valida no schema da spec


async def test_importar_duas_vezes_nao_duplica_e_nao_muda_nada(erp_app, erp_client, seed):
    primeira = (await _importar(erp_client, seed)).json()
    contagens = await _contagens(erp_app)

    segunda = await _importar(erp_client, seed)

    assert segunda.status_code == 200
    assert segunda.json() == {"id": seed["id"], "criado": False, "apiKey": None}
    assert await _contagens(erp_app) == contagens
    assert contagens["merchants"] == 1 and contagens["items"] == len(seed["items"])
    lido = await _get_merchant(erp_client, primeira["apiKey"])
    assert lido.json() == seed


async def test_importacao_rejeita_json_fora_do_schema_sem_gravar_nada(erp_app, erp_client, seed):
    ruim = copy.deepcopy(seed)
    ruim["items"][0]["unit"] = "XX"  # unidade fora da spec

    resposta = await _importar(erp_client, ruim)

    assert resposta.status_code == 422
    assert await _contagens(erp_app) == {t.__tablename__: 0 for t in TABELAS}


async def test_importacao_rejeita_preco_com_moeda_invalida(erp_client, seed):
    ruim = copy.deepcopy(seed)
    ruim["services"][0]["serviceArea"]["geoRadius"]["radius"][0]["price"]["currency"] = "real"

    assert (await _importar(erp_client, ruim)).status_code == 422


async def test_importacao_com_referencia_quebrada_e_rejeitada(erp_app, erp_client, seed):
    ruim = copy.deepcopy(seed)
    ruim["itemOffers"][0]["itemId"] = "00000000-0000-0000-0000-000000000000"

    resposta = await _importar(erp_client, ruim)

    assert resposta.status_code == 422
    assert any("não existe" in erro for erro in resposta.json()["detail"])


# ---------------------------------------------------------------- autenticação


async def test_get_merchant_exige_api_key(erp_client, seed):
    chave = (await _importar(erp_client, seed)).json()["apiKey"]

    sem = await erp_client.get("/v1/merchant")
    errada = await _get_merchant(erp_client, "chave-inventada")
    bearer = await erp_client.get("/v1/merchant", headers={"Authorization": f"Bearer {chave}"})

    assert sem.status_code == 401
    assert errada.status_code == 401
    assert bearer.status_code == 200


async def test_rotacionar_chave_invalida_a_anterior(erp_client, seed):
    antiga = (await _importar(erp_client, seed)).json()["apiKey"]

    nova = (await erp_client.post(f"/erp/merchants/{seed['id']}/api-key")).json()["apiKey"]

    assert (await _get_merchant(erp_client, antiga)).status_code == 401
    assert (await _get_merchant(erp_client, nova)).status_code == 200


# ---------------------------------------------------------------- ERP: merchant e catálogo


async def test_criar_merchant_no_erp_devolve_chave_e_cardapio_vazio_valido(erp_client, seed):
    corpo = {"status": "AVAILABLE", "TTL": 3600, "basicInfo": seed["basicInfo"]}

    criado = await erp_client.post("/erp/merchants", json=corpo)

    assert criado.status_code == 201, criado.text
    chave = criado.json()["apiKey"]
    lido = await _get_merchant(erp_client, chave)
    assert lido.status_code == 200
    assert lido.json()["items"] == [] and lido.json()["services"] == []
    assert lido.json()["basicInfo"] == seed["basicInfo"]


async def test_criar_merchant_com_id_repetido_retorna_409(erp_client, seed):
    await _importar(erp_client, seed)
    corpo = {"id": seed["id"], "basicInfo": seed["basicInfo"]}

    assert (await erp_client.post("/erp/merchants", json=corpo)).status_code == 409


async def test_alterar_cardapio_atualiza_last_update(erp_client, seed):
    chave = (await _importar(erp_client, seed)).json()["apiKey"]
    antes = (await _get_merchant(erp_client, chave)).json()["lastUpdate"]
    novo_item = copy.deepcopy(seed["items"][0])
    novo_item["id"] = "11111111-1111-1111-1111-111111111111"
    novo_item["name"] = "Item novo"

    resposta = await erp_client.post(f"/erp/merchants/{seed['id']}/items", json=novo_item)

    assert resposta.status_code == 201, resposta.text
    depois = (await _get_merchant(erp_client, chave)).json()
    assert depois["lastUpdate"] > antes
    assert depois["items"][-1] == novo_item


async def test_apagar_item_referenciado_por_oferta_e_rejeitado_sem_mudar_nada(
    erp_app, erp_client, seed
):
    chave = (await _importar(erp_client, seed)).json()["apiKey"]
    item_usado = seed["itemOffers"][0]["itemId"]

    resposta = await erp_client.delete(f"/erp/merchants/{seed['id']}/items/{item_usado}")

    assert resposta.status_code == 422
    assert (await _get_merchant(erp_client, chave)).json() == seed


async def test_substituir_servico_com_horarios_pelo_erp(erp_client, seed):
    chave = (await _importar(erp_client, seed)).json()["apiKey"]
    servico = copy.deepcopy(seed["services"][0])
    servico["serviceHours"]["weekHours"][0]["timePeriods"]["endTime"] = "23:30:00.000Z"

    resposta = await erp_client.put(
        f"/erp/merchants/{seed['id']}/services/{servico['id']}", json=servico
    )

    assert resposta.status_code == 200, resposta.text
    lido = (await _get_merchant(erp_client, chave)).json()
    assert lido["services"][0]["serviceHours"] == servico["serviceHours"]


async def test_id_do_corpo_diferente_da_url_e_rejeitado(erp_client, seed):
    await _importar(erp_client, seed)
    item = copy.deepcopy(seed["items"][0])

    resposta = await erp_client.put(f"/erp/merchants/{seed['id']}/items/outro-id", json=item)

    assert resposta.status_code == 422


async def test_merchant_inexistente_retorna_404(erp_client):
    assert (await erp_client.get("/erp/merchants/nao-existe")).status_code == 404


# ---------------------------------------------------------------- CLI


def _carregar_cli():
    spec = importlib.util.spec_from_file_location(
        "importar_merchant", ROOT / "scripts" / "importar_merchant.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_cli_duas_vezes_nao_duplica_dados(tmp_path, monkeypatch, erp_settings, seed):
    url = erp_settings.database_url
    _criar_tabelas(url)
    arquivo = tmp_path / "seed.json"
    arquivo.write_text(json.dumps(seed), encoding="utf-8")
    cli = _carregar_cli()
    monkeypatch.setattr(cli, "get_settings", lambda: erp_settings)

    assert cli.main([str(arquivo)]) == 0
    primeira = _contagens_url(url)
    assert cli.main([str(arquivo)]) == 0

    assert _contagens_url(url) == primeira
    assert primeira["merchants"] == 1


def test_cli_rejeita_arquivo_invalido_com_codigo_1(tmp_path, monkeypatch, erp_settings, seed):
    _criar_tabelas(erp_settings.database_url)
    ruim = copy.deepcopy(seed)
    ruim["items"][0]["unit"] = "XX"
    arquivo = tmp_path / "ruim.json"
    arquivo.write_text(json.dumps(ruim), encoding="utf-8")
    cli = _carregar_cli()
    monkeypatch.setattr(cli, "get_settings", lambda: erp_settings)

    assert cli.main([str(arquivo)]) == 1


def _criar_tabelas(url: str) -> None:
    async def criar() -> None:
        db = Database(url)
        await db.create_all(Base)
        await db.dispose()

    asyncio.run(criar())


def _contagens_url(url: str) -> dict[str, int]:
    async def contar() -> dict[str, int]:
        db = Database(url)
        try:
            async with db.sessionmaker() as session:
                return {
                    t.__tablename__: await session.scalar(select(func.count()).select_from(t))
                    for t in TABELAS
                }
        finally:
            await db.dispose()

    return asyncio.run(contar())
