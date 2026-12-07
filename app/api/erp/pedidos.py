"""Pedidos recebidos da OA e ações do ERP sobre eles (`/erp/orders`)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.models.pedido import PedidoRow
from app.services import acoes, integracao
from app.services.catalogo import NaoEncontrado
from app.services.maquina_pedido import TransicaoInvalida

router = APIRouter(prefix="/erp/orders", tags=["erp-pedidos"])

Sessao = Annotated[AsyncSession, Depends(get_session)]

# Ações sem corpo: o ERP só precisa do id do pedido.
ACOES_SIMPLES = ("confirm", "preparing", "readyForPickup", "dispatch", "pickedUp", "delivered")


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
        except NaoEncontrado as e:
            raise HTTPException(404, str(e)) from e
        except TransicaoInvalida as e:
            raise HTTPException(422, str(e)) from e
        except acoes.AcaoRecusada as e:
            raise HTTPException(422, f"a OA recusou {acao}: {e.motivo}") from e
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
