"""Ações do ERP sobre o pedido (ERP → OA): confere, envia, registra em order_actions.

- Transição (confirm, preparing, ..., cancelamentos): checada antes; ação repetida é idempotente.
- tracking: checada pela flag sendTracking; a OA responde 202.
- validateCode: síncrono e sem reenvio; a resposta da OA é devolvida ao chamador.

Erro temporário da OA (sem resposta ou 5xx) deixa a ação PENDENTE para reenvio com backoff
(ver reenviar_pendentes). Recusa da OA (4xx) fica RECUSADA e não é repetida.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.integrations.oa_client import ClienteOA, OAErro
from app.models.pedido import AcaoPedidoRow, PedidoRow
from app.services import integracao, maquina_pedido, pedidos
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


async def _cliente_do_pedido(
    sessionmaker: async_sessionmaker, http: httpx.AsyncClient, pedido: PedidoRow
) -> ClienteOA:
    async with sessionmaker() as session:
        vinculo, integrado = await integracao._carregar(session, pedido.vinculo_id)
    return integracao._cliente(http, sessionmaker, vinculo, integrado)


async def _atualizar_dados(
    sessionmaker: async_sessionmaker, http: httpx.AsyncClient, pedido_id: str
) -> None:
    """Relê o pedido na OA e grava o status novo. Falha aqui não desfaz a ação já aceita."""
    pedido = await _pedido(sessionmaker, pedido_id)
    cliente = await _cliente_do_pedido(sessionmaker, http, pedido)
    try:
        dados = await cliente.pedido(pedido_id)
    except OAErro:
        log.warning("não consegui reler o pedido %s após a ação", pedido_id)
        return
    async with sessionmaker() as session:
        linha = await session.get(PedidoRow, pedido_id)
        andamento = await pedidos.calcular_andamento(session, pedido_id, dados)
        pedidos.aplicar_pedido(
            linha,
            vinculo_id=linha.vinculo_id,
            merchant_id=linha.merchant_id,
            dados=dados,
            andamento=andamento,
            agora=_agora(),
        )
        await session.commit()


async def _gravar(sessionmaker: async_sessionmaker, linha_id: str, **campos: Any) -> None:
    async with sessionmaker() as session:
        linha = await session.get(AcaoPedidoRow, linha_id)
        for coluna, valor in campos.items():
            setattr(linha, coluna, valor)
        linha.atualizado_em = _agora()
        await session.commit()


async def _chamar_oa(cliente: ClienteOA, pedido_id: str, acao: str, corpo: dict | None) -> None:
    if acao == "tracking":
        await cliente.rastrear(pedido_id, corpo or {})
    else:
        await cliente.acao_pedido(pedido_id, acao, corpo)


async def enviar(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    linha_id: str,
    pedido_id: str,
    acao: str,
) -> str:
    """Envia a ação à OA e atualiza o log. Devolve "OK", "IDEMPOTENTE", "PENDENTE", "ESGOTADA" ou
    "SUBSTITUIDA" (a linha já não estava PENDENTE: não é enviada).

    Levanta AcaoRecusada quando a OA recusa (4xx); a linha do log fica RECUSADA.
    """
    async with sessionmaker() as session:
        linha = await session.get(AcaoPedidoRow, linha_id)
    if linha.estado != "PENDENTE":
        # Substituída por uma ação manual depois que o reenvio a escolheu: não manda de novo.
        return "SUBSTITUIDA"
    pedido = await _pedido(sessionmaker, pedido_id)
    cliente = await _cliente_do_pedido(sessionmaker, http, pedido)
    tentativas = linha.tentativas + 1
    try:
        await _chamar_oa(cliente, pedido_id, acao, linha.corpo)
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
            return "ESGOTADA" if esgotou else "PENDENTE"
        # Recusa. Pode ser só a corrida em que a OA já chegou ao status pedido: confere antes.
        if acao != "tracking":
            await _atualizar_dados(sessionmaker, http, pedido_id)
            pedido = await _pedido(sessionmaker, pedido_id)
            andamento, cancelamento = await pedidos.estado_atual(sessionmaker, pedido)
            if maquina_pedido.alcancado(acao, pedido.dados, andamento, cancelamento):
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
    if acao != "tracking":
        await _atualizar_dados(sessionmaker, http, pedido_id)
    return "OK"


async def _encerrar_pendentes(sessionmaker: async_sessionmaker, pedido_id: str) -> None:
    """Uma ação manual substitui as PENDENTE do mesmo pedido: elas deixam de ser reenviadas."""
    async with sessionmaker() as session:
        await session.execute(
            update(AcaoPedidoRow)
            .where(AcaoPedidoRow.pedido_id == pedido_id, AcaoPedidoRow.estado == "PENDENTE")
            .values(
                estado="SUBSTITUIDA",
                erro="substituída por ação manual",
                proxima_tentativa=None,
                atualizado_em=_agora(),
            )
        )
        await session.commit()


async def _registrar_pendente(
    sessionmaker: async_sessionmaker,
    pedido_id: str,
    acao: str,
    corpo: dict | None,
) -> str:
    agora = _agora()
    linha_id = str(uuid.uuid4())
    await _encerrar_pendentes(sessionmaker, pedido_id)
    async with sessionmaker() as session:
        session.add(
            AcaoPedidoRow(
                id=linha_id,
                pedido_id=pedido_id,
                acao=acao,
                estado="PENDENTE",
                tentativas=0,
                corpo=corpo,
                criado_em=agora,
                atualizado_em=agora,
            )
        )
        await session.commit()
    return linha_id


async def executar(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    pedido_id: str,
    acao: str,
    corpo: dict | None = None,
) -> str:
    """Confere a ação (sem chamar a OA se não vale), registra e envia.

    Devolve "OK", "IDEMPOTENTE", "PENDENTE" ou "ESGOTADA". Levanta TransicaoInvalida,
    AcaoRecusada ou NaoEncontrado."""
    pedido = await _pedido(sessionmaker, pedido_id)
    andamento, cancelamento = await pedidos.estado_atual(sessionmaker, pedido)
    if acao == "tracking":
        maquina_pedido.verificar_rastreio(pedido.dados, andamento)
    elif maquina_pedido.verificar(acao, pedido.dados, andamento, cancelamento):
        return "IDEMPOTENTE"
    linha_id = await _registrar_pendente(sessionmaker, pedido_id, acao, corpo)
    return await enviar(sessionmaker, http, linha_id, pedido_id, acao)


async def validar_codigo(
    sessionmaker: async_sessionmaker,
    http: httpx.AsyncClient,
    pedido_id: str,
    codigo: str,
) -> str | None:
    """validateCode síncrono. Devolve None se o código vale, ou o motivo que a OA informou.

    Não é reenviado: a resposta precisa ser dada agora. Erro da OA sobe como OAErro."""
    pedido = await _pedido(sessionmaker, pedido_id)
    maquina_pedido.verificar_codigo(pedido.dados)
    cliente = await _cliente_do_pedido(sessionmaker, http, pedido)
    linha_id = await _registrar_pendente(sessionmaker, pedido_id, "validateCode", None)
    try:
        motivo = await cliente.validar_codigo(pedido_id, codigo)
    except OAErro as e:
        await _gravar(sessionmaker, linha_id, estado="ERRO", status_http=e.status, erro=e.detalhe)
        raise
    await _gravar(
        sessionmaker,
        linha_id,
        estado="OK" if motivo is None else "RECUSADA",
        tentativas=1,
        status_http=200 if motivo is None else 400,
        erro=motivo,
    )
    return motivo


__all__ = ["AcaoRecusada", "TransicaoInvalida", "enviar", "executar", "validar_codigo"]


async def reenviar_pendentes(sessionmaker: async_sessionmaker, http: httpx.AsyncClient) -> int:
    """Reenvia as ações PENDENTE cuja hora de nova tentativa chegou. Devolve quantas tentou.

    Uma ação que falha de novo espera mais (backoff) e, ao acabar as tentativas, fica ESGOTADA.
    Erro de uma ação não impede as outras."""
    agora = _agora()
    async with sessionmaker() as session:
        pendentes = (
            await session.execute(
                select(AcaoPedidoRow.id, AcaoPedidoRow.pedido_id, AcaoPedidoRow.acao).where(
                    AcaoPedidoRow.estado == "PENDENTE",
                    AcaoPedidoRow.proxima_tentativa <= agora,
                )
            )
        ).all()
    for linha_id, pedido_id, acao in pendentes:
        try:
            await enviar(sessionmaker, http, linha_id, pedido_id, acao)
        except AcaoRecusada:
            pass  # recusada pela OA: já registrada como RECUSADA, não se repete
        except Exception:
            log.exception("falha ao reenviar a ação %s do pedido %s", acao, pedido_id)
    return len(pendentes)
