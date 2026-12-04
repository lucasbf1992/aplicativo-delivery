"""Rotas /mock para preparar e inspecionar o simulador (usadas pelos testes e pela pessoa que
desenvolve). Não fazem parte da spec da OA."""

from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from mock_oa.models import MockClienteRow, MockMerchantRow, MockTokenRow

router = APIRouter(prefix="/mock", tags=["mock"])

Sessao = Annotated[AsyncSession, Depends(get_session)]


class ClienteNovo(BaseModel):
    client_id: str
    client_secret: str
    merchant_id: str


@router.post("/clientes", status_code=201)
async def registrar_cliente(corpo: ClienteNovo, session: Sessao) -> dict:
    """Cadastra a credencial que a OA emitiu para um merchant (substitui se já existir)."""
    linha = await session.get(MockClienteRow, corpo.client_id)
    if linha is None:
        linha = MockClienteRow(client_id=corpo.client_id)
        session.add(linha)
    linha.client_secret = corpo.client_secret
    linha.merchant_id = corpo.merchant_id
    await session.commit()
    return {"client_id": corpo.client_id, "merchant_id": corpo.merchant_id}


@router.delete("/clientes/{client_id}", status_code=204)
async def revogar_cliente(client_id: str, session: Sessao) -> Response:
    """Remove a credencial e os tokens dela: as próximas chamadas com ela falham."""
    linha = await session.get(MockClienteRow, client_id)
    if linha is None:
        raise HTTPException(404, "cliente desconhecido")
    await session.execute(delete(MockTokenRow).where(MockTokenRow.merchant_id == linha.merchant_id))
    await session.delete(linha)
    await session.commit()
    return Response(status_code=204)


@router.post("/tokens/revogar", status_code=204)
async def revogar_tokens(session: Sessao) -> Response:
    """Invalida todos os tokens emitidos (para testar a renovação após 401)."""
    await session.execute(delete(MockTokenRow))
    await session.commit()
    return Response(status_code=204)


@router.get("/merchants/{merchant_id}")
async def ver_merchant(merchant_id: str, session: Sessao) -> dict:
    """O que a OA guarda do merchant: onde ler, último resultado e último cardápio lido."""
    linha = await session.get(MockMerchantRow, merchant_id)
    if linha is None:
        raise HTTPException(404, "merchant desconhecido")
    return {
        "merchant_id": linha.merchant_id,
        "oa_merchant_id": linha.oa_merchant_id,
        "base_url": linha.base_url,
        "tem_api_key": linha.api_key is not None,
        "ultimo_status": linha.ultimo_status,
        "ultimo_info": linha.ultimo_info,
        "ultimo_last_update": linha.ultimo_last_update,
        "ultima_leitura_em": linha.ultima_leitura_em
        and linha.ultima_leitura_em.replace(tzinfo=UTC).isoformat(),
        "ultimo_snapshot": linha.ultimo_snapshot,
    }
