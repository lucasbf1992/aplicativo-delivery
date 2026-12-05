"""Entrada de pedidos: grava cada evento uma vez (dedupe por eventId) e busca o pedido na OA.

Usado pelo webhook (POST /v1/newEvent) e, no futuro, pelo polling. O ack da OA só deve ser
enviado depois de `registrar_evento` retornar, porque o evento já está gravado.
"""

import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.pedido import PedidoEventoRow, PedidoRow
from app.schemas.opendelivery.event import Event
from app.services import integracao

log = logging.getLogger(__name__)


async def registrar_evento(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
    evento: Event,
) -> bool:
    """Grava o evento e o pedido. Devolve False se o evento já tinha sido gravado (duplicado)."""
    async with sessionmaker() as session:
        if await session.get(PedidoEventoRow, evento.eventId) is not None:
            return False
        session.add(
            PedidoEventoRow(
                event_id=evento.eventId,
                vinculo_id=vinculo_id,
                order_id=evento.orderId,
                event_type=str(evento.eventType),
                recebido_em=datetime.now(UTC),
            )
        )
        try:
            await session.commit()
        except IntegrityError:
            # Outra entrega do mesmo evento (webhook e polling ao mesmo tempo) chegou primeiro.
            await session.rollback()
            return False

    await _buscar_pedido(sessionmaker, http, vinculo_id, evento.orderId)
    return True


async def _buscar_pedido(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
    order_id: str,
) -> None:
    async with sessionmaker() as session:
        carregado = await integracao._carregar(session, vinculo_id)
    if carregado is None:
        return
    vinculo, integrado = carregado
    cliente = integracao._cliente(http, sessionmaker, vinculo, integrado)
    dados = await cliente.pedido(order_id)
    async with sessionmaker() as session:
        linha = await session.get(PedidoRow, order_id)
        if linha is None:
            session.add(
                PedidoRow(
                    id=order_id,
                    vinculo_id=vinculo_id,
                    dados=dados,
                    atualizado_em=datetime.now(UTC),
                )
            )
        else:
            linha.dados = dados
            linha.atualizado_em = datetime.now(UTC)
        await session.commit()
