"""Entrada de pedidos: webhook e polling gravam cada evento uma vez (dedupe por eventId).

Ordem de gravação: primeiro busca o pedido na OA, depois grava evento e pedido numa transação só.
Se a OA falhar, nada é gravado e o erro sobe: o polling não faz ack, e o evento volta na próxima.
"""

import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.integration import IntegrationRow, MerchantIntegrationRow
from app.models.pedido import PedidoEventoRow, PedidoRow
from app.schemas.opendelivery.event import ACK_BATCH_LIMIT, AckEvent, Event
from app.services import integracao

log = logging.getLogger(__name__)


async def registrar_evento(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
    evento: Event,
) -> bool:
    """Grava o evento e o pedido. Devolve False se o evento já estava gravado (duplicado)."""
    async with sessionmaker() as session:
        if await session.get(PedidoEventoRow, evento.eventId) is not None:
            return False
    dados = await _buscar_pedido(sessionmaker, http, vinculo_id, evento.orderId)
    agora = datetime.now(UTC)
    async with sessionmaker() as session:
        session.add(
            PedidoEventoRow(
                event_id=evento.eventId,
                vinculo_id=vinculo_id,
                order_id=evento.orderId,
                event_type=str(evento.eventType),
                recebido_em=agora,
            )
        )
        linha = await session.get(PedidoRow, evento.orderId)
        if linha is None:
            session.add(
                PedidoRow(
                    id=evento.orderId, vinculo_id=vinculo_id, dados=dados, atualizado_em=agora
                )
            )
        else:
            linha.dados = dados
            linha.atualizado_em = agora
        try:
            await session.commit()
        except IntegrityError:
            # Outra entrega do mesmo evento (webhook e polling ao mesmo tempo) chegou primeiro.
            await session.rollback()
            return False
    return True


async def _buscar_pedido(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
    order_id: str,
) -> dict:
    async with sessionmaker() as session:
        carregado = await integracao._carregar(session, vinculo_id)
    vinculo, integrado = carregado
    cliente = integracao._cliente(http, sessionmaker, vinculo, integrado)
    return await cliente.pedido(order_id)


async def consultar_polling(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
) -> int:
    """GET /v1/events:polling para um vínculo, grava cada evento e só depois faz o ack, em lotes
    de até 100. Devolve quantos eventos novos foram gravados."""
    async with sessionmaker() as session:
        carregado = await integracao._carregar(session, vinculo_id)
    if carregado is None:
        return 0
    vinculo, integrado = carregado
    cliente = integracao._cliente(http, sessionmaker, vinculo, integrado)
    eventos = await cliente.polling(vinculo.merchant_id)
    novos = 0
    for evento in eventos:
        if await registrar_evento(sessionmaker, http, vinculo_id, evento):
            novos += 1
    acks = [AckEvent.from_event(evento) for evento in eventos]
    for inicio in range(0, len(acks), ACK_BATCH_LIMIT):
        await cliente.confirmar_eventos(acks[inicio : inicio + ACK_BATCH_LIMIT])
    return novos


async def ciclo_polling(sessionmaker: async_sessionmaker, http: httpx.AsyncClient) -> None:
    """Consulta todos os vínculos de integrações com polling ligado. Erro de um vínculo não
    impede os outros."""
    async with sessionmaker() as session:
        ids = (
            await session.scalars(
                select(MerchantIntegrationRow.id)
                .join(IntegrationRow, IntegrationRow.id == MerchantIntegrationRow.integration_id)
                .where(
                    IntegrationRow.polling_ativo.is_(True),
                    MerchantIntegrationRow.api_key_hash.is_not(None),
                )
            )
        ).all()
    for vid in ids:
        try:
            await consultar_polling(sessionmaker, http, vid)
        except Exception:
            log.exception("falha no polling do vínculo %s", vid)
