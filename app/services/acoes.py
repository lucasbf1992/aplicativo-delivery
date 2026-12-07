"""Ações do ERP sobre o pedido (ERP → OA): confere a transição, envia, registra em order_actions.

Erro temporário da OA (sem resposta ou 5xx) deixa a ação PENDENTE para reenvio com backoff.
Recusa da OA (4xx) fica RECUSADA e não é repetida. Ação já no status de destino é idempotente.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.integrations.oa_client import OAErro
from app.models.pedido import AcaoPedidoRow, PedidoRow
from app.services import integracao, maquina_pedido
from app.services.catalogo import NaoEncontrado
from app.services.maquina_pedido import TransicaoInvalida

log = logging.getLogger(__name__)

MAX_TENTATIVAS = 5
BACKOFF_BASE = timedelta(seconds=30)


class AcaoRecusada(Exception):
    """A OA recusou a ação (4xx). `motivo` é o título que ela informou."""

    def __init__(self, motivo: str) -> None:
        super().__init__(motivo)
        self.motivo = motivo


def proxima_tentativa(tentativas: int, agora: datetime) -> datetime:
    return agora + BACKOFF_BASE * (2**tentativas)


def _agora() -> datetime:
    return datetime.now(UTC)


async def _pedido(sessionmaker: async_sessionmaker, pedido_id: str) -> PedidoRow:
    async with sessionmaker() as session:
        pedido = await session.get(PedidoRow, pedido_id)
    if pedido is None:
        raise NaoEncontrado(f"pedido {pedido_id} não existe")
    return pedido


async def _atualizar_dados(
    sessionmaker: async_sessionmaker, http: httpx.AsyncClient, pedido_id: str
) -> None:
    """Relê o pedido na OA e grava o status novo. Falha aqui não desfaz a ação já aceita."""
    pedido = await _pedido(sessionmaker, pedido_id)
    async with sessionmaker() as session:
        carregado = await integracao._carregar(session, pedido.vinculo_id)
    vinculo, integrado = carregado
    cliente = integracao._cliente(http, sessionmaker, vinculo, integrado)
    try:
        dados = await cliente.pedido(pedido_id)
    except OAErro:
        log.warning("não consegui reler o pedido %s após a ação", pedido_id)
        return
    async with sessionmaker() as session:
        linha = await session.get(PedidoRow, pedido_id)
        linha.dados = dados
        linha.atualizado_em = _agora()
        await session.commit()


async def _gravar(sessionmaker: async_sessionmaker, linha_id: str, **campos) -> None:
    async with sessionmaker() as session:
        linha = await session.get(AcaoPedidoRow, linha_id)
        for coluna, valor in campos.items():
            setattr(linha, coluna, valor)
        linha.atualizado_em = _agora()
        await session.commit()


async def enviar(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    linha_id: str,
    pedido_id: str,
    acao: str,
) -> str:
    """Envia a ação à OA e atualiza o log. Devolve "OK", "IDEMPOTENTE" ou "PENDENTE".

    Levanta AcaoRecusada quando a OA recusa; a linha do log fica RECUSADA.
    """
    pedido = await _pedido(sessionmaker, pedido_id)
    async with sessionmaker() as session:
        linha = await session.get(AcaoPedidoRow, linha_id)
        carregado = await integracao._carregar(session, pedido.vinculo_id)
    vinculo, integrado = carregado
    cliente = integracao._cliente(http, sessionmaker, vinculo, integrado)
    tentativas = linha.tentativas + 1
    try:
        await cliente.acao_pedido(pedido_id, acao)
    except OAErro as e:
        if e.status is None or e.status >= 500:
            esgotou = tentativas >= MAX_TENTATIVAS
            await _gravar(
                sessionmaker,
                linha_id,
                estado="ESGOTADA" if esgotou else "PENDENTE",
                tentativas=tentativas,
                status_http=e.status,
                erro=e.detalhe,
                proxima_tentativa=None if esgotou else proxima_tentativa(tentativas, _agora()),
            )
            return "PENDENTE" if not esgotou else "ESGOTADA"
        # Corrida: a OA pode ter chegado ao status de destino por outro caminho.
        await _atualizar_dados(sessionmaker, http, pedido_id)
        pedido = await _pedido(sessionmaker, pedido_id)
        if maquina_pedido.situacao(pedido.dados) == maquina_pedido.REGRAS[acao].destino:
            await _gravar(
                sessionmaker,
                linha_id,
                estado="OK",
                tentativas=tentativas,
                status_http=e.status,
                erro=None,
                proxima_tentativa=None,
            )
            return "IDEMPOTENTE"
        await _gravar(
            sessionmaker,
            linha_id,
            estado="RECUSADA",
            tentativas=tentativas,
            status_http=e.status,
            erro=e.detalhe,
            proxima_tentativa=None,
        )
        raise AcaoRecusada(e.detalhe) from e
    await _gravar(
        sessionmaker,
        linha_id,
        estado="OK",
        tentativas=tentativas,
        status_http=200,
        erro=None,
        proxima_tentativa=None,
    )
    await _atualizar_dados(sessionmaker, http, pedido_id)
    return "OK"


async def executar(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    pedido_id: str,
    acao: str,
) -> str:
    """Confere a transição (sem chamar a OA se não vale), registra a ação e a envia.

    Devolve "OK", "IDEMPOTENTE" ou "PENDENTE". Levanta TransicaoInvalida, AcaoRecusada ou
    NaoEncontrado."""
    pedido = await _pedido(sessionmaker, pedido_id)
    if maquina_pedido.verificar(acao, pedido.dados):
        return "IDEMPOTENTE"
    agora = _agora()
    linha_id = str(uuid.uuid4())
    async with sessionmaker() as session:
        session.add(
            AcaoPedidoRow(
                id=linha_id,
                pedido_id=pedido_id,
                acao=acao,
                estado="PENDENTE",
                tentativas=0,
                criado_em=agora,
                atualizado_em=agora,
            )
        )
        await session.commit()
    return await enviar(sessionmaker, http, linha_id, pedido_id, acao)


__all__ = ["AcaoRecusada", "TransicaoInvalida", "executar", "enviar"]
