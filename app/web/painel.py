"""Painel inicial do /admin (T8.27): pedidos de hoje, vínculos com erro, eventos sem ack."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.services import painel
from app.web.acesso import DEPENDENCIAS_PROTEGIDAS
from app.web.templating import pagina

router = APIRouter(prefix="/admin", include_in_schema=False, dependencies=DEPENDENCIAS_PROTEGIDAS)
Sessao = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def inicio(request: Request, session: Sessao) -> Response:
    return pagina(
        request,
        "painel.html",
        pedidos_hoje=await painel.pedidos_de_hoje(session),
        vinculos_com_erro=await painel.vinculos_com_erro(session),
        eventos_pendentes=await painel.eventos_pendentes_de_ack(session),
    )
