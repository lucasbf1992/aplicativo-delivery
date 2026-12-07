"""Entrada de pedidos: webhook e polling gravam cada evento uma vez (dedupe por eventId).

Ordem de gravação: primeiro busca o pedido na OA, depois grava evento e pedido numa transação só.
Se a OA falhar, nada é gravado e o erro sobe: o polling não faz ack, e o evento volta na próxima.
"""

import logging
from datetime import UTC, datetime

import httpx
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations.oa_client import OAErro
from app.models.integration import IntegrationRow, MerchantIntegrationRow
from app.models.pedido import PedidoEventoRow, PedidoRow
from app.schemas.opendelivery.event import ACK_BATCH_LIMIT, AckEvent, Event
from app.services import integracao, maquina_pedido

log = logging.getLogger(__name__)

ORIGEM_WEBHOOK = "WEBHOOK"
ORIGEM_POLLING = "POLLING"


def _data(texto: str | None) -> datetime | None:
    if not texto:
        return None
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def aplicar_pedido(
    linha: PedidoRow,
    *,
    vinculo_id: str,
    merchant_id: str,
    dados: dict,
    andamento: str | None,
    agora: datetime,
) -> None:
    """Grava o JSON da OA e as colunas de consulta (loja, tipo, status de andamento, criação)."""
    linha.vinculo_id = vinculo_id
    linha.dados = dados
    linha.atualizado_em = agora
    linha.merchant_id = merchant_id
    linha.tipo = dados.get("type")
    linha.status = andamento
    linha.criado_em = _data(dados.get("createdAt"))


async def _tipos_gravados(session: AsyncSession, pedido_id: str) -> list[str]:
    tipos = await session.scalars(
        select(PedidoEventoRow.event_type)
        .where(PedidoEventoRow.order_id == pedido_id)
        .order_by(PedidoEventoRow.recebido_em)
    )
    return list(tipos.all())


async def calcular_andamento(session: AsyncSession, pedido_id: str, dados: dict) -> str | None:
    """Andamento do pedido: lastEvent, andamento gravado e eventos (ver maquina_pedido)."""
    linha = await session.get(PedidoRow, pedido_id)
    return maquina_pedido.andamento_de(
        dados.get("lastEvent"),
        await _tipos_gravados(session, pedido_id),
        linha.status if linha is not None else None,
    )


async def estado_atual(
    sessionmaker: async_sessionmaker, pedido: PedidoRow
) -> tuple[str | None, str | None]:
    """(andamento, cancelamento) do pedido, com o andamento gravado e o histórico de agora."""
    async with sessionmaker() as session:
        tipos = await _tipos_gravados(session, pedido.id)
    ultimo = pedido.dados.get("lastEvent")
    return (
        maquina_pedido.andamento_de(ultimo, tipos, pedido.status),
        maquina_pedido.cancelamento_de(ultimo, tipos),
    )


async def registrar_evento(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    vinculo_id: str,
    evento: Event,
    origem: str = ORIGEM_WEBHOOK,
) -> bool:
    """Grava o evento e o pedido. Devolve False se o evento já estava gravado (duplicado)."""
    async with sessionmaker() as session:
        if await session.get(PedidoEventoRow, evento.eventId) is not None:
            return False
    dados = await _buscar_pedido(sessionmaker, http, vinculo_id, evento.orderId)
    agora = datetime.now(UTC)
    async with sessionmaker() as session:
        vinculo = await session.get(MerchantIntegrationRow, vinculo_id)
        session.add(
            PedidoEventoRow(
                event_id=evento.eventId,
                vinculo_id=vinculo_id,
                order_id=evento.orderId,
                event_type=str(evento.eventType),
                recebido_em=agora,
                origem=origem,
            )
        )
        await session.flush()  # o evento novo entra no cálculo do andamento
        andamento = await calcular_andamento(session, evento.orderId, dados)
        linha = await session.get(PedidoRow, evento.orderId)
        if linha is None:
            linha = PedidoRow(id=evento.orderId)
            session.add(linha)
        aplicar_pedido(
            linha,
            vinculo_id=vinculo_id,
            merchant_id=vinculo.merchant_id,
            dados=dados,
            andamento=andamento,
            agora=agora,
        )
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
        vinculo, integrado = await integracao._carregar(session, vinculo_id)
    cliente = integracao._cliente(http, sessionmaker, vinculo, integrado)
    return await cliente.pedido(order_id)


async def _marcar_ack(sessionmaker: async_sessionmaker, event_ids: list[str]) -> None:
    async with sessionmaker() as session:
        await session.execute(
            update(PedidoEventoRow)
            .where(PedidoEventoRow.event_id.in_(event_ids))
            .values(ack_em=datetime.now(UTC))
        )
        await session.commit()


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
    eventos = _validos(await cliente.polling(vinculo.merchant_id), vinculo_id)
    novos = 0
    for evento in eventos:
        if await registrar_evento(sessionmaker, http, vinculo_id, evento, ORIGEM_POLLING):
            novos += 1
    acks = [AckEvent.from_event(evento) for evento in eventos]
    for inicio in range(0, len(acks), ACK_BATCH_LIMIT):
        lote = acks[inicio : inicio + ACK_BATCH_LIMIT]
        await cliente.confirmar_eventos(lote)
        await _marcar_ack(sessionmaker, [a.id for a in lote])
    return novos


def _validos(brutos: list, vinculo_id: str) -> list[Event]:
    """Evento que não valida é registrado no log e deixado de fora: não recebe ack, e a OA o
    devolve de novo na próxima consulta. Os demais seguem normalmente."""
    eventos = []
    for bruto in brutos:
        try:
            eventos.append(Event.model_validate(bruto))
        except ValidationError:
            log.warning(
                "evento inválido ignorado no polling do vínculo %s (eventId=%s)",
                vinculo_id,
                bruto.get("eventId") if isinstance(bruto, dict) else None,
            )
    return eventos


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
        except OAErro as e:
            # OA fora do ar ou recusando: uma linha no log; o próximo ciclo tenta de novo.
            log.warning("polling do vínculo %s falhou: %s", vid, e)
        except Exception:
            log.exception("falha no polling do vínculo %s", vid)


async def listar(
    session: AsyncSession,
    *,
    merchant_id: str | None = None,
    status: str | None = None,
    tipo: str | None = None,
    de: datetime | None = None,
    ate: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[int, list[PedidoRow]]:
    """Pedidos recebidos, do mais novo para o mais antigo. Devolve (total, página)."""
    filtros = []
    if merchant_id:
        filtros.append(PedidoRow.merchant_id == merchant_id)
    if status:
        filtros.append(PedidoRow.status == status)
    if tipo:
        filtros.append(PedidoRow.tipo == tipo)
    if de:
        filtros.append(PedidoRow.criado_em >= de)
    if ate:
        filtros.append(PedidoRow.criado_em <= ate)
    total = await session.scalar(select(func.count()).select_from(PedidoRow).where(*filtros))
    linhas = (
        await session.scalars(
            select(PedidoRow)
            .where(*filtros)
            .order_by(PedidoRow.criado_em.desc(), PedidoRow.id)
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return total, list(linhas)


async def contar_do_vinculo(session: AsyncSession, vinculo_ids: list[str]) -> tuple[int, int]:
    """Pedidos e eventos gravados nesses vínculos: é o que apagar o vínculo leva junto (cascade)."""
    if not vinculo_ids:
        return 0, 0
    pedidos = await session.scalar(
        select(func.count()).select_from(PedidoRow).where(PedidoRow.vinculo_id.in_(vinculo_ids))
    )
    eventos = await session.scalar(
        select(func.count())
        .select_from(PedidoEventoRow)
        .where(PedidoEventoRow.vinculo_id.in_(vinculo_ids))
    )
    return pedidos or 0, eventos or 0


async def ler(session: AsyncSession, pedido_id: str) -> PedidoRow | None:
    return await session.get(PedidoRow, pedido_id)


async def eventos(session: AsyncSession, pedido_id: str) -> list[PedidoEventoRow]:
    """Eventos recebidos de um pedido, em ordem de recebimento."""
    linhas = await session.scalars(
        select(PedidoEventoRow)
        .where(PedidoEventoRow.order_id == pedido_id)
        .order_by(PedidoEventoRow.recebido_em)
    )
    return list(linhas.all())
