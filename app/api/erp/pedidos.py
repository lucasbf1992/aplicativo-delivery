"""Pedidos recebidos da OA e ações do ERP sobre eles (`/erp/orders`)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.integrations.oa_client import OAErro
from app.models.pedido import PedidoRow
from app.services import integracao

router = APIRouter(prefix="/erp/orders", tags=["erp-pedidos"])

Sessao = Annotated[AsyncSession, Depends(get_session)]

ACOES = {
    "confirm",
    "preparing",
    "readyForPickup",
    "dispatch",
    "pickedUp",
    "delivered",
}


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


@router.post("/{pedido_id}/{acao}", status_code=204)
async def agir_no_pedido(pedido_id: str, acao: str, request: Request, session: Sessao) -> None:
    """Envia a ação à OA. Se a OA recusar (ex.: ação não permitida para o tipo do pedido),
    responde 422 com o motivo dela; o ERP não altera o pedido localmente."""
    if acao not in ACOES:
        raise HTTPException(404, f"ação {acao} não existe")
    linha = await session.get(PedidoRow, pedido_id)
    if linha is None:
        raise HTTPException(404, f"pedido {pedido_id} não existe")
    carregado = await integracao._carregar(session, linha.vinculo_id)
    if carregado is None:
        raise HTTPException(404, "vínculo do pedido não existe")
    vinculo, integrado = carregado
    cliente = integracao._cliente(
        request.app.state.http, request.app.state.db.sessionmaker, vinculo, integrado
    )
    try:
        await cliente.acao_pedido(pedido_id, acao)
    except OAErro as e:
        raise HTTPException(422, f"a OA recusou {acao}: {e.detalhe}") from e
