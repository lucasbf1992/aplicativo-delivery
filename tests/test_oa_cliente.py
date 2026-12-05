"""Cliente OA com respx: cache de token, renovação antes do vencimento, um único retry após 401,
timeouts explícitos e erros mapeados para OAErro."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx

from app.integrations.oa_client import CacheMemoria, ClienteOA, OAErro
from app.schemas.opendelivery import merchant as od

BASE = "https://oa.test"
MERCHANT = "11222333000181-1e656de1-e23f-5e6f-bc5c-b6e99ce9d5e4"


def _token(valor: str, expires_in: int = 3600) -> httpx.Response:
    return httpx.Response(
        200, json={"access_token": valor, "token_type": "bearer", "expires_in": expires_in}
    )


def _cliente(http: httpx.AsyncClient, cache: CacheMemoria | None = None) -> ClienteOA:
    return ClienteOA(http, BASE, "cliente-1", "segredo-1", cache or CacheMemoria())


def _info() -> od.MerchantAPIInfo:
    return od.MerchantAPIInfo.model_validate(
        {"getMerchantURL": {"baseURL": "http://erp/v1/merchant", "apiKey": "chave"}}
    )


async def test_token_e_reaproveitado_enquanto_valido():
    with respx.mock(assert_all_called=False) as mock:
        rota_token = mock.post(f"{BASE}/oauth/token").mock(side_effect=[_token("t1")])
        mock.put(f"{BASE}/v1/merchantOnboarding").respond(204)
        async with httpx.AsyncClient() as http:
            cliente = _cliente(http)
            await cliente.onboarding(MERCHANT, _info())
            await cliente.onboarding(MERCHANT, _info())

    assert rota_token.call_count == 1


async def test_token_perto_do_vencimento_e_renovado():
    cache = CacheMemoria()
    await cache.gravar("velho", datetime.now(UTC) + timedelta(seconds=30))  # dentro da margem
    with respx.mock(assert_all_called=False) as mock:
        rota_token = mock.post(f"{BASE}/oauth/token").mock(side_effect=[_token("novo")])
        rota_status = mock.get(f"{BASE}/v1/merchantStatus").respond(
            200, json={"lastRead": "2026-12-04T10:00:00Z", "status": "SUCCESS"}
        )
        async with httpx.AsyncClient() as http:
            await _cliente(http, cache).status(MERCHANT)

    assert rota_token.call_count == 1
    assert rota_status.calls.last.request.headers["Authorization"] == "Bearer novo"


async def test_401_renova_uma_vez_e_repete_a_chamada():
    with respx.mock(assert_all_called=False) as mock:
        rota_token = mock.post(f"{BASE}/oauth/token").mock(side_effect=[_token("a"), _token("b")])
        rota_menu = mock.post(f"{BASE}/v1/menuUpdated").mock(
            side_effect=[httpx.Response(401), httpx.Response(204)]
        )
        async with httpx.AsyncClient() as http:
            await _cliente(http).menu_atualizado("loja-1")

    assert rota_token.call_count == 2
    assert rota_menu.call_count == 2
    assert rota_menu.calls[1].request.headers["Authorization"] == "Bearer b"


async def test_401_persistente_vira_erro_sem_laco():
    with respx.mock(assert_all_called=False) as mock:
        rota_token = mock.post(f"{BASE}/oauth/token").mock(side_effect=[_token("a"), _token("b")])
        mock.post(f"{BASE}/v1/menuUpdated").respond(401, text="nope")
        async with httpx.AsyncClient() as http:
            with pytest.raises(OAErro) as erro:
                await _cliente(http).menu_atualizado("loja-1")

    assert erro.value.status == 401
    assert rota_token.call_count == 2


async def test_credenciais_recusadas_no_token_viram_erro():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{BASE}/oauth/token").respond(401, text="credenciais inválidas")
        async with httpx.AsyncClient() as http:
            with pytest.raises(OAErro) as erro:
                await _cliente(http).status(MERCHANT)

    assert erro.value.status == 401


async def test_timeout_e_conexao_viram_oaerro_sem_status():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{BASE}/oauth/token").mock(side_effect=httpx.ConnectTimeout("demorou"))
        async with httpx.AsyncClient() as http:
            with pytest.raises(OAErro) as erro:
                await _cliente(http).menu_atualizado("loja-1")

    assert erro.value.status is None


async def test_chamadas_levam_timeout_explicito():
    capturados: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        capturados.append(request)
        return httpx.Response(204)

    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{BASE}/oauth/token").mock(side_effect=lambda r: _token("t"))
        mock.post(f"{BASE}/v1/menuUpdated").mock(side_effect=responder)
        async with httpx.AsyncClient() as http:
            await _cliente(http).menu_atualizado("loja-1")

    timeout = capturados[0].extensions["timeout"]
    assert timeout["connect"] == 5.0 and timeout["read"] == 10.0


async def test_menu_atualizado_manda_corpo_vazio():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{BASE}/oauth/token").mock(side_effect=lambda r: _token("t"))
        rota = mock.post(f"{BASE}/v1/menuUpdated").respond(204)
        async with httpx.AsyncClient() as http:
            await _cliente(http).menu_atualizado("loja-1")

    assert rota.calls.last.request.content == b""
    assert rota.calls.last.request.url.params["merchantId"] == "loja-1"


async def test_onboarding_le_orderingappmerchantid_da_resposta():
    with respx.mock(assert_all_called=False) as mock:
        mock.post(f"{BASE}/oauth/token").mock(side_effect=lambda r: _token("t"))
        mock.put(f"{BASE}/v1/merchantOnboarding").respond(
            201,
            json={
                "getMerchantURL": {"baseURL": "http://erp/v1/merchant"},
                "orderingAppMerchantId": "oa-42",
            },
        )
        async with httpx.AsyncClient() as http:
            resposta = await _cliente(http).onboarding(MERCHANT, _info())

    assert resposta is not None and resposta.orderingAppMerchantId == "oa-42"
