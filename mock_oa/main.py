from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from app.api import health
from app.core.database import Database
from mock_oa import ferramentas, oa
from mock_oa.config import MockSettings, get_mock_settings
from mock_oa.models import MockBase


def create_mock_app(settings: MockSettings | None = None) -> FastAPI:
    settings = settings or get_mock_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.db = Database(settings.database_url, settings.sql_echo)
        # Cliente para o mock ler GET /v1/merchant do ERP; testes trocam por um roteado.
        app.state.http = httpx.AsyncClient()
        # O mock não precisa de migrações: recria as tabelas ao subir.
        await app.state.db.create_all(MockBase)
        yield
        await app.state.http.aclose()
        await app.state.db.dispose()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(oa.router)
    app.include_router(ferramentas.router)
    return app


app = create_mock_app()
