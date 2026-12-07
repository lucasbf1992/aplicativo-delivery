"""Pedidos recebidos da OA e ações do ERP sobre eles (`/erp/orders`)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.integrations.oa_client import OAErro
from app.models.pedido import PedidoRow
from app.schemas.opendelivery.order import OrderTracking, RequestCancelled, RequestDenied
from app.services import acoes, integracao
from app.services.catalogo import NaoEncontrado
from app.services.maquina_pedido import TransicaoInvalida

router = APIRouter(prefix="/erp/orders", tags=["erp-pedidos"])

Sessao = Annotated[AsyncSession, Depends(get_session)]

# Ações sem corpo: o ERP só precisa do id do pedido.
ACOES_SIMPLES = (
    "confirm",
    "preparing",
    "readyForPickup",
    "dispatch",
    "pickedUp",
    "delivered",
    "acceptCancellation",
)


def _pedido_api(linha: PedidoRow) -> dict:
    return {
        "id": linha.id,
        "vinculo_id": linha.vinculo_id,
        "atualizado_em": integracao._iso(linha.atualizado_em),
        "dados": linha.dados,
    }


@router.get("")
async def listar_pedidos(session: Sessao) -> list[dict]:
    linhas = (await session.scalars(select(PedidoRow).order_by(PedidoRow.atualizado_em))).all()
    return [_pedido_api(linha) for linha in linhas]


@router.get("/{pedido_id}")
async def ler_pedido(pedido_id: str, session: Sessao) -> dict:
    linha = await session.get(PedidoRow, pedido_id)
    if linha is None:
        raise HTTPException(404, f"pedido {pedido_id} não existe")
    return _pedido_api(linha)


def _erro_da_acao(e: Exception, acao: str) -> HTTPException:
    if isinstance(e, NaoEncontrado):
        return HTTPException(404, str(e))
    if isinstance(e, TransicaoInvalida):
        return HTTPException(422, str(e))
    if isinstance(e, acoes.AcaoRecusada):
        return HTTPException(422, f"a OA recusou {acao}: {e.motivo}")
    return HTTPException(502, f"OA indisponível para {acao}: {e}")


def _rota_de_acao(acao: str) -> Callable:
    async def agir(pedido_id: str, request: Request) -> Response:
        """Envia a ação à OA.

        204 = aceita (ou o pedido já estava no status pedido); 202 = a OA está fora e a ação
        foi guardada para reenvio; 422 = o status ou tipo do pedido não permite, ou a OA recusou.
        """
        try:
            resultado = await acoes.executar(
                request.app.state.db.sessionmaker, request.app.state.http, pedido_id, acao
            )
        except (NaoEncontrado, TransicaoInvalida, acoes.AcaoRecusada) as e:
            raise _erro_da_acao(e, acao) from e
        if resultado == "PENDENTE":
            return Response(status_code=202)
        return Response(status_code=204)

    agir.__name__ = f"agir_{acao}"
    return agir


for _acao in ACOES_SIMPLES:
    router.add_api_route(
        f"/{{pedido_id}}/{_acao}",
        _rota_de_acao(_acao),
        methods=["POST"],
        status_code=204,
        tags=["erp-pedidos"],
        summary=f"Envia a ação {_acao} à OA",
    )


@router.post("/{pedido_id}/tracking", status_code=202)
async def enviar_tracking(pedido_id: str, request: Request) -> Response:
    """Informa a entrega à OA (corpo `OrderTracking` da spec). Só vale se a loja pediu
    (`sendTracking`). 202 = aceito; se a OA estiver fora, fica para reenvio, também 202."""
    try:
        corpo = OrderTracking.model_validate(await request.json()).to_od()
    except (ValidationError, ValueError) as e:
        raise HTTPException(422, "corpo inválido: informe deliveryTrackingInfo") from e
    try:
        await acoes.executar(
            request.app.state.db.sessionmaker,
            request.app.state.http,
            pedido_id,
            "tracking",
            corpo,
        )
    except (NaoEncontrado, TransicaoInvalida, acoes.AcaoRecusada) as e:
        raise _erro_da_acao(e, "tracking") from e
    return Response(status_code=202)


@router.post("/{pedido_id}/validateCode")
async def validar_codigo(
    pedido_id: str,
    request: Request,
    deliveryCode: Annotated[str, Query(min_length=1, max_length=20)],
) -> dict:
    """Confere com a OA o código de entrega informado pelo cliente. Síncrono, sem reenvio.

    200 com `valido` true ou false (com o motivo da OA). 502 se a OA não responder."""
    try:
        motivo = await acoes.validar_codigo(
            request.app.state.db.sessionmaker, request.app.state.http, pedido_id, deliveryCode
        )
    except (NaoEncontrado, TransicaoInvalida) as e:
        raise _erro_da_acao(e, "validateCode") from e
    except OAErro as e:
        raise HTTPException(502, f"OA indisponível para validateCode: {e.detalhe}") from e
    if motivo is None:
        return {"valido": True}
    return {"valido": False, "motivo": motivo}


async def _acao_com_corpo(pedido_id: str, request: Request, acao: str, corpo: dict) -> Response:
    try:
        await acoes.executar(
            request.app.state.db.sessionmaker, request.app.state.http, pedido_id, acao, corpo
        )
    except (NaoEncontrado, TransicaoInvalida, acoes.AcaoRecusada) as e:
        raise _erro_da_acao(e, acao) from e
    return Response(status_code=204)


@router.post("/{pedido_id}/requestCancellation", status_code=204)
async def pedir_cancelamento(pedido_id: str, corpo: RequestCancelled, request: Request) -> Response:
    """Cancelamento iniciado pelo ERP (a OA responde 202 e o pedido só é cancelado quando o
    evento CANCELLED chegar). Ação repetida ou fora do status dá 422 sem chamar a OA."""
    return await _acao_com_corpo(
        pedido_id,
        request,
        "requestCancellation",
        corpo.model_dump(by_alias=True, exclude_none=True),
    )


@router.post("/{pedido_id}/denyCancellation", status_code=204)
async def negar_cancelamento(pedido_id: str, corpo: RequestDenied, request: Request) -> Response:
    """Nega um cancelamento pedido pelo cliente/aplicativo (ORDER_CANCELLATION_REQUEST)."""
    return await _acao_com_corpo(
        pedido_id, request, "denyCancellation", corpo.model_dump(by_alias=True, exclude_none=True)
    )
