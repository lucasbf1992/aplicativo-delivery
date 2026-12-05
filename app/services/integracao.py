"""Fluxos ERP → OA: vínculo com onboarding, aviso de cardápio e consulta de status.

Falha da OA fica registrada no vínculo (status FALHOU + erro) e pode ser consultada; nunca desfaz
nem bloqueia a gravação feita no ERP. Não há fila de reenvio: quem quiser tentar de novo chama a
rota de novo (ver app/api/erp/integracoes.py).
"""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import generate_api_key, hash_api_key
from app.integrations.oa_client import ClienteOA, OAErro
from app.models.integration import IntegrationRow, MerchantIntegrationRow, OATokenRow
from app.models.merchant import MerchantRow
from app.schemas.opendelivery import merchant as od
from app.services import catalogo

log = logging.getLogger(__name__)

PENDENTE = "PENDENTE"
OK = "OK"
FALHOU = "FALHOU"


def agora() -> datetime:
    return datetime.now(UTC)


def _utc(valor: datetime) -> datetime:
    return valor.astimezone(UTC) if valor.tzinfo else valor.replace(tzinfo=UTC)


def _iso(valor: datetime | None) -> str | None:
    if valor is None:
        return None
    return _utc(valor).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class CacheBanco:
    """Token em `oa_tokens`, um registro por vínculo: sobrevive a reinícios do ERP."""

    def __init__(self, sessionmaker: async_sessionmaker, vinculo_id: str) -> None:
        self.sessionmaker = sessionmaker
        self.vinculo_id = vinculo_id

    async def ler(self) -> tuple[str, datetime] | None:
        async with self.sessionmaker() as session:
            linha = await session.get(OATokenRow, self.vinculo_id)
        if linha is None:
            return None
        return linha.access_token, _utc(linha.expires_at)

    async def gravar(self, token: str, expira_em: datetime) -> None:
        async with self.sessionmaker() as session:
            linha = await session.get(OATokenRow, self.vinculo_id)
            if linha is None:
                linha = OATokenRow(vinculo_id=self.vinculo_id)
                session.add(linha)
            linha.access_token = token
            linha.expires_at = expira_em
            await session.commit()


async def _carregar(
    session: AsyncSession, vinculo_id: str
) -> tuple[MerchantIntegrationRow, IntegrationRow] | None:
    vinculo = await session.get(MerchantIntegrationRow, vinculo_id)
    if vinculo is None:
        return None
    integracao = await session.get(IntegrationRow, vinculo.integration_id)
    return vinculo, integracao


def _cliente(
    http: httpx.AsyncClient,
    sessionmaker: async_sessionmaker,
    vinculo: MerchantIntegrationRow,
    integracao: IntegrationRow,
) -> ClienteOA:
    return ClienteOA(
        http,
        integracao.base_url,
        vinculo.client_id,
        vinculo.client_secret,
        CacheBanco(sessionmaker, vinculo.id),
    )


async def _registrar(sessionmaker: async_sessionmaker, vinculo_id: str, **campos: Any) -> None:
    async with sessionmaker() as session:
        vinculo = await session.get(MerchantIntegrationRow, vinculo_id)
        if vinculo is None:
            return
        for coluna, valor in campos.items():
            setattr(vinculo, coluna, valor)
        vinculo.atualizado_em = agora()
        await session.commit()


async def criar_vinculo(
    session: AsyncSession,
    merchant_id: str,
    integration_id: str,
    client_id: str,
    client_secret: str,
) -> str:
    """Cria o vínculo (ainda sem falar com a OA). Devolve o ID do vínculo."""
    if await session.get(MerchantRow, merchant_id) is None:
        raise catalogo.NaoEncontrado(f"merchant {merchant_id} não existe")
    if await session.get(IntegrationRow, integration_id) is None:
        raise catalogo.NaoEncontrado(f"integração {integration_id} não existe")
    ja_existe = await session.scalar(
        select(MerchantIntegrationRow.id).where(
            MerchantIntegrationRow.merchant_id == merchant_id,
            MerchantIntegrationRow.integration_id == integration_id,
        )
    )
    if ja_existe is not None:
        raise catalogo.Conflito("este merchant já está vinculado a esta integração")
    vinculo = MerchantIntegrationRow(
        id=str(uuid4()),
        merchant_id=merchant_id,
        integration_id=integration_id,
        client_id=client_id,
        client_secret=client_secret,
        onboarding_status=PENDENTE,
        criado_em=agora(),
        atualizado_em=agora(),
    )
    session.add(vinculo)
    await session.commit()
    return vinculo.id


async def enviar_onboarding(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    public_base_url: str,
    vinculo_id: str,
) -> None:
    """PUT /v1/merchantOnboarding com uma API key nova, só deste vínculo.

    A chave vai em claro para a OA, e o ERP guarda só o hash, no próprio vínculo. O hash novo só
    é gravado se a OA aceitar: se o onboarding falhar, a chave anterior deste vínculo continua
    valendo. As chaves das outras OAs não são tocadas.
    """
    async with sessionmaker() as session:
        carregado = await _carregar(session, vinculo_id)
        if carregado is None:
            raise catalogo.NaoEncontrado(f"vínculo {vinculo_id} não existe")
        vinculo, integracao = carregado
        merchant_id = vinculo.merchant_id
        chave = generate_api_key()
        info = od.MerchantAPIInfo.model_validate(
            {
                "getMerchantURL": {
                    "baseURL": f"{public_base_url.rstrip('/')}/v1/merchant",
                    "apiKey": chave,
                }
            }
        )
        cliente = _cliente(http, sessionmaker, vinculo, integracao)
    try:
        resposta = await cliente.onboarding(merchant_id, info)
    except OAErro as e:
        await _registrar(
            sessionmaker,
            vinculo_id,
            onboarding_status=FALHOU,
            onboarding_erro=str(e),
            onboarding_em=agora(),
        )
        return
    await _registrar(
        sessionmaker,
        vinculo_id,
        api_key_hash=hash_api_key(chave),
        onboarding_status=OK,
        onboarding_erro=None,
        oa_merchant_id=(resposta.orderingAppMerchantId if resposta else None)
        or vinculo.oa_merchant_id,
        onboarding_em=agora(),
    )


async def notificar_cardapio(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    merchant_id: str,
    vinculo_id: str | None = None,
) -> None:
    """POST /v1/menuUpdated para cada vínculo que tem uma chave aceita pela OA (ou só para um).

    O critério é a chave, não o último onboarding: depois de um onboarding refeito que falhou, a
    OA continua com a chave anterior e segue precisando do aviso.
    """
    async with sessionmaker() as session:
        consulta = select(MerchantIntegrationRow.id).where(
            MerchantIntegrationRow.merchant_id == merchant_id,
            MerchantIntegrationRow.api_key_hash.is_not(None),
        )
        if vinculo_id is not None:
            consulta = consulta.where(MerchantIntegrationRow.id == vinculo_id)
        ids = list((await session.scalars(consulta)).all())

    for vid in ids:
        async with sessionmaker() as session:
            carregado = await _carregar(session, vid)
        if carregado is None:
            continue
        vinculo, integracao = carregado
        cliente = _cliente(http, sessionmaker, vinculo, integracao)
        try:
            await cliente.menu_atualizado(merchant_id)
        except OAErro as e:
            await _registrar(
                sessionmaker, vid, menu_status=FALHOU, menu_erro=str(e), menu_em=agora()
            )
        else:
            await _registrar(sessionmaker, vid, menu_status=OK, menu_erro=None, menu_em=agora())


async def notificar_cardapio_em_segundo_plano(
    sessionmaker: async_sessionmaker, http: httpx.AsyncClient, merchant_id: str
) -> None:
    """Usada depois da resposta HTTP: nunca levanta, para não derrubar o worker de tarefas."""
    try:
        await notificar_cardapio(sessionmaker, http, merchant_id)
    except Exception:
        log.exception("falha ao avisar a OA sobre o cardápio do merchant %s", merchant_id)


async def consultar_status(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
) -> od.MerchantStatus:
    """GET /v1/merchantStatus. Guarda a última resposta no vínculo; erro da OA é propagado."""
    async with sessionmaker() as session:
        carregado = await _carregar(session, vinculo_id)
    if carregado is None:
        raise catalogo.NaoEncontrado(f"vínculo {vinculo_id} não existe")
    vinculo, integracao = carregado
    status = await _cliente(http, sessionmaker, vinculo, integracao).status(vinculo.merchant_id)
    await _registrar(sessionmaker, vinculo_id, status_oa=status.to_od(), status_oa_em=agora())
    return status


def vinculo_api(vinculo: MerchantIntegrationRow) -> dict:
    """Visão do vínculo para a API. O client_secret nunca entra aqui."""
    return {
        "id": vinculo.id,
        "merchant_id": vinculo.merchant_id,
        "integration_id": vinculo.integration_id,
        "client_id": vinculo.client_id,
        "oa_merchant_id": vinculo.oa_merchant_id,
        "onboarding": {
            "status": vinculo.onboarding_status,
            "erro": vinculo.onboarding_erro,
            "em": _iso(vinculo.onboarding_em),
        },
        "cardapio": {
            "status": vinculo.menu_status,
            "erro": vinculo.menu_erro,
            "em": _iso(vinculo.menu_em),
        },
        "status_oa": vinculo.status_oa,
        "status_oa_em": _iso(vinculo.status_oa_em),
    }


def integracao_api(integracao: IntegrationRow) -> dict:
    return {
        "id": integracao.id,
        "nome": integracao.nome,
        "base_url": integracao.base_url,
        "app_id": integracao.app_id,
        "polling_ativo": integracao.polling_ativo,
    }


async def ver_vinculo(sessionmaker: async_sessionmaker, vinculo_id: str) -> dict:
    async with sessionmaker() as session:
        vinculo = await session.get(MerchantIntegrationRow, vinculo_id)
    if vinculo is None:
        raise catalogo.NaoEncontrado(f"vínculo {vinculo_id} não existe")
    return vinculo_api(vinculo)
