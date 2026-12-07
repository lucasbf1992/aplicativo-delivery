"""Cliente httpx da Ordering Application (OA), visto pelo ERP (Software Service).

Regras:
- Token OAuth2 client_credentials por vínculo (a spec exige uma credencial por merchant).
- O token fica em um `CacheToken` (banco na aplicação, memória nos testes) e é renovado 60 s
  antes de expirar.
- Um 401 provoca uma única renovação do token e uma repetição; um segundo 401 vira erro.
- Toda chamada tem timeout explícito (conexão 5 s, leitura/escrita 10 s).
"""

from datetime import UTC, datetime, timedelta
from typing import Protocol

import httpx

from app.schemas.opendelivery import merchant as od
from app.schemas.opendelivery.auth import HEADER_POLLING_MERCHANTS, TokenRequest, TokenResponse

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
MARGEM_RENOVACAO = timedelta(seconds=60)


class OAErro(Exception):
    """A OA respondeu com erro (`status`), ou não respondeu (`status` é None: timeout, conexão)."""

    def __init__(self, status: int | None, detalhe: str) -> None:
        super().__init__(f"OA {status if status is not None else 'sem resposta'}: {detalhe}")
        self.status = status
        self.detalhe = detalhe


class CacheToken(Protocol):
    async def ler(self) -> tuple[str, datetime] | None: ...

    async def gravar(self, token: str, expira_em: datetime) -> None: ...


class CacheMemoria:
    def __init__(self) -> None:
        self._valor: tuple[str, datetime] | None = None

    async def ler(self) -> tuple[str, datetime] | None:
        return self._valor

    async def gravar(self, token: str, expira_em: datetime) -> None:
        self._valor = (token, expira_em)


def _titulo(resposta: httpx.Response) -> str:
    """Motivo que a OA informa em `title` (Problem JSON); cai no texto se não houver."""
    try:
        titulo = resposta.json().get("title")
    except ValueError:
        titulo = None
    return str(titulo) if titulo else resposta.text[:300]


def _garantir_ok(resposta: httpx.Response) -> None:
    if resposta.status_code >= 300:
        raise OAErro(resposta.status_code, _titulo(resposta))


class ClienteOA:
    def __init__(
        self,
        http: httpx.AsyncClient,
        base_url: str,
        client_id: str,
        client_secret: str,
        cache: CacheToken,
    ) -> None:
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self.cache = cache

    async def token(self, *, forcar: bool = False) -> str:
        if not forcar:
            guardado = await self.cache.ler()
            if guardado and guardado[1] - MARGEM_RENOVACAO > datetime.now(UTC):
                return guardado[0]
        return await self._emitir_token()

    async def _emitir_token(self) -> str:
        pedido = TokenRequest(client_id=self.client_id, client_secret=self.client_secret)
        resposta = await self._enviar("POST", "/oauth/token", data=pedido.to_od())
        _garantir_ok(resposta)
        token = TokenResponse.model_validate(resposta.json())
        # Sem expires_in, o token vale zero segundos: pede de novo na próxima chamada.
        expira_em = datetime.now(UTC) + timedelta(seconds=token.expires_in or 0)
        await self.cache.gravar(token.access_token, expira_em)
        return token.access_token

    async def _enviar(
        self,
        metodo: str,
        caminho: str,
        *,
        token: str | None = None,
        headers: dict[str, str] | None = None,
        **corpo,
    ) -> httpx.Response:
        cabecalhos = {"Authorization": f"Bearer {token}"} if token else {}
        cabecalhos |= headers or {}
        try:
            return await self.http.request(
                metodo,
                self.base_url + caminho,
                headers=cabecalhos,
                timeout=TIMEOUT,
                **corpo,
            )
        except httpx.HTTPError as e:
            raise OAErro(None, f"{type(e).__name__}: {e}") from e

    async def _autenticado(self, metodo: str, caminho: str, **corpo) -> httpx.Response:
        resposta = await self._enviar(metodo, caminho, token=await self.token(), **corpo)
        if resposta.status_code == 401:
            resposta = await self._enviar(
                metodo, caminho, token=await self.token(forcar=True), **corpo
            )
        return resposta

    async def onboarding(
        self, merchant_id: str, info: od.MerchantAPIInfo
    ) -> od.MerchantAPIInfo | None:
        """PUT /v1/merchantOnboarding?merchantId=..."""
        resposta = await self._autenticado(
            "PUT",
            "/v1/merchantOnboarding",
            params={"merchantId": merchant_id},
            json=info.to_od(),
        )
        _garantir_ok(resposta)
        if resposta.status_code == 204 or not resposta.content:
            return None
        return od.MerchantAPIInfo.model_validate(resposta.json())

    async def menu_atualizado(self, merchant_id: str) -> None:
        """POST /v1/menuUpdated?merchantId=...: a OA relê GET /v1/merchant dessa loja.

        O id vai sempre: com mais de uma loja na OA, sem ele a OA responde 400 (decisão D2).
        """
        resposta = await self._autenticado(
            "POST",
            "/v1/menuUpdated",
            params={"merchantId": merchant_id},
            content=b"",
        )
        _garantir_ok(resposta)

    async def pedido(self, order_id: str) -> dict:
        """GET /v1/orders/{orderId}: pedido completo, como a OA devolveu."""
        resposta = await self._autenticado("GET", f"/v1/orders/{order_id}")
        _garantir_ok(resposta)
        return resposta.json()

    async def polling(self, merchant_id: str) -> list[dict]:
        """GET /v1/events:polling só para esta loja. Com uma credencial para várias lojas (hub),
        sem o cabeçalho a OA devolve os eventos de todas, e a loja errada receberia o pedido.

        Devolve os itens crus: quem chama valida um a um, para que um evento ruim não derrube
        os outros."""
        resposta = await self._autenticado(
            "GET",
            "/v1/events:polling",
            headers={HEADER_POLLING_MERCHANTS: merchant_id},
        )
        _garantir_ok(resposta)
        if resposta.status_code == 204 or not resposta.content:
            return []
        itens = resposta.json()
        return itens if isinstance(itens, list) else []

    async def confirmar_eventos(self, acks: list) -> None:
        """POST /v1/events/acknowledgment: lote de até 100 eventos já gravados no ERP."""
        resposta = await self._autenticado(
            "POST", "/v1/events/acknowledgment", json=[a.to_od() for a in acks]
        )
        _garantir_ok(resposta)

    async def acao_pedido(self, order_id: str, acao: str, corpo: dict | None = None) -> None:
        """POST /v1/orders/{orderId}/{acao} (confirm, preparing, ..., requestCancellation).

        `corpo` só nas ações que pedem (cancelamentos). Recusa da OA (4xx/5xx) vira OAErro.
        """
        resposta = (
            await self._autenticado("POST", f"/v1/orders/{order_id}/{acao}", json=corpo)
            if corpo is not None
            else await self._autenticado("POST", f"/v1/orders/{order_id}/{acao}")
        )
        _garantir_ok(resposta)

    async def validar_codigo(self, order_id: str, codigo: str) -> str | None:
        """POST /v1/orders/{orderId}/validateCode?deliveryCode=... (síncrono).

        Devolve None se o código vale; o título da OA se ela o recusa (400)."""
        resposta = await self._autenticado(
            "POST", f"/v1/orders/{order_id}/validateCode", params={"deliveryCode": codigo}
        )
        if resposta.status_code == 400:
            return _titulo(resposta)
        _garantir_ok(resposta)
        return None

    async def rastrear(self, order_id: str, corpo: dict) -> None:
        """POST /v1/orders/{orderId}/tracking: informações da entrega (202)."""
        resposta = await self._autenticado("POST", f"/v1/orders/{order_id}/tracking", json=corpo)
        _garantir_ok(resposta)

    async def status(self, merchant_id: str) -> od.MerchantStatus:
        """GET /v1/merchantStatus?merchantId=..."""
        resposta = await self._autenticado(
            "GET", "/v1/merchantStatus", params={"merchantId": merchant_id}
        )
        _garantir_ok(resposta)
        return od.MerchantStatus.model_validate(resposta.json())


__all__ = ["ClienteOA", "CacheMemoria", "CacheToken", "OAErro", "TIMEOUT"]
