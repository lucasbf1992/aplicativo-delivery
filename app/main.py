from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
from app.api.erp import router as erp_router
from app.api.opendelivery import router as opendelivery_router
from app.core.config import Settings, get_settings
from app.core.database import Database


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.db = Database(settings.database_url, settings.sql_echo)
        yield
        await app.state.db.dispose()

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.include_router(health.router)
    app.include_router(erp_router)
    app.include_router(opendelivery_router)
    return app


app = create_app()
