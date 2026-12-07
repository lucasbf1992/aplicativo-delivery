import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import health
from app.api.deps import exigir_admin
from app.api.erp import eventos_router, integracoes_router, pedidos_router
from app.api.erp import router as erp_router
from app.api.opendelivery import router as opendelivery_router
from app.core.config import Settings, get_settings
from app.core.database import Database
from app.services import acoes, pedidos
from app.web import cardapio, integracoes, painel, restaurantes
from app.web import pedidos as pedidos_admin
from app.web import rotas as rotas_admin
from app.web.templating import DIR as DIR_WEB

log = logging.getLogger(__name__)


TAGS_DOCUMENTACAO = [
    {"name": "open-delivery", "description": "Rotas que a OA chama no ERP (Software Service)."},
    {
        "name": "erp-integracoes",
        "description": "Cadastro de OAs, vínculos merchant × OA, onboarding e cardápio.",
    },
    {
        "name": "erp-pedidos",
        "description": "Pedidos recebidos: consulta, eventos e ações enviadas à OA.",
    },
    {"name": "erp-merchants", "description": "Catálogo de lojas e cardápio no ERP."},
    {"name": "health", "description": "Verificação de saúde do serviço."},
]


async def _laco(app: FastAPI, intervalo: int, tarefa: Callable[..., Awaitable[object]]) -> None:
    """Roda `tarefa` a cada `intervalo` segundos. Erro é registrado e o laço segue."""
    while True:
        try:
            await tarefa(app.state.db.sessionmaker, app.state.http)
        except Exception:
            log.exception("falha em tarefa de segundo plano; tentando de novo no próximo ciclo")
        await asyncio.sleep(intervalo)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.db = Database(settings.database_url, settings.sql_echo)
        # Cliente HTTP compartilhado para chamar a OA; testes podem trocá-lo por um roteado.
        app.state.http = httpx.AsyncClient()
        tarefas = []
        if settings.polling_enabled:
            tarefas.append(
                asyncio.create_task(
                    _laco(app, settings.polling_interval_seconds, pedidos.ciclo_polling)
                )
            )
            tarefas.append(
                asyncio.create_task(
                    _laco(app, settings.reenvio_intervalo_seconds, acoes.reenviar_pendentes)
                )
            )
        yield
        for tarefa in tarefas:
            tarefa.cancel()
            with suppress(asyncio.CancelledError):
                await tarefa
        await app.state.http.aclose()
        await app.state.db.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
        openapi_tags=TAGS_DOCUMENTACAO,
    )
    app.include_router(health.router)
    # /erp é a API de administração: exige o token de administrador. /v1 (OA) não muda.
    protegido = [Depends(exigir_admin)]
    app.include_router(erp_router, dependencies=protegido)
    app.include_router(integracoes_router, dependencies=protegido)
    app.include_router(pedidos_router, dependencies=protegido)
    app.include_router(eventos_router, dependencies=protegido)
    app.include_router(opendelivery_router)
    # Interface /admin: sessões em memória (um processo), arquivos estáticos (HTMX e CSS) locais.
    app.state.sessoes = {}
    app.include_router(rotas_admin.publico)
    app.include_router(rotas_admin.protegido)
    app.include_router(painel.router)
    app.include_router(pedidos_admin.router)
    app.include_router(restaurantes.router)
    app.include_router(cardapio.router)
    app.include_router(integracoes.router)
    app.include_router(integracoes.vinculos)
    app.mount("/admin/static", StaticFiles(directory=DIR_WEB / "static"), name="admin-static")
    rotas_admin.registrar_erros(app)
    return app


app = create_app()
