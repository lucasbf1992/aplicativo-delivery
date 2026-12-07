"""Números do painel do /admin (T8.27): pedidos de hoje, vínculos com falha, eventos sem ack."""

from datetime import UTC, datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.integration import MerchantIntegrationRow
from app.models.pedido import PedidoEventoRow, PedidoRow
from app.services.integracao import FALHOU


async def pedidos_de_hoje(session: AsyncSession) -> dict[str, int]:
    """Pedidos de hoje (desde 00:00 UTC), por status de andamento.

    "Hoje" é a data de criação da OA; se ela não veio, vale a última atualização do pedido.
    """
    inicio = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    hoje = or_(
        PedidoRow.criado_em >= inicio,
        and_(PedidoRow.criado_em.is_(None), PedidoRow.atualizado_em >= inicio),
    )
    linhas = await session.execute(
        select(PedidoRow.status, func.count()).where(hoje).group_by(PedidoRow.status)
    )
    return {status or "SEM STATUS": total for status, total in linhas.all()}


async def vinculos_com_erro(session: AsyncSession) -> list[MerchantIntegrationRow]:
    """Vínculos em que o onboarding ou o aviso de cardápio falhou."""
    return list(
        (
            await session.scalars(
                select(MerchantIntegrationRow).where(
                    or_(
                        MerchantIntegrationRow.onboarding_status == FALHOU,
                        MerchantIntegrationRow.menu_status == FALHOU,
                    )
                )
            )
        ).all()
    )


async def eventos_pendentes_de_ack(session: AsyncSession) -> int:
    """Eventos recebidos por polling que ainda não foram confirmados (ack)."""
    return await session.scalar(
        select(func.count())
        .select_from(PedidoEventoRow)
        .where(PedidoEventoRow.origem == "POLLING", PedidoEventoRow.ack_em.is_(None))
    )
