from collections.abc import AsyncIterator

import httpx
import pytest
from asgi_lifespan import LifespanManager

from app.core.config import Settings
from app.main import create_app
from mock_oa.config import MockSettings
from mock_oa.main import create_mock_app
from tests.helpers_pedidos import _reset_pedido_oa, oa_mock, seed  # noqa: F401 (fixtures)


@pytest.fixture
def erp_settings(tmp_path) -> Settings:
    return Settings(database_url=f"sqlite+aiosqlite:///{tmp_path}/erp.db", polling_enabled=False)


@pytest.fixture
def mock_settings(tmp_path) -> MockSettings:
    return MockSettings(database_url=f"sqlite+aiosqlite:///{tmp_path}/mock_oa.db")


@pytest.fixture
async def erp_app(erp_settings) -> AsyncIterator:
    app = create_app(erp_settings)
    async with LifespanManager(app):
        from app.models import Base

        await app.state.db.create_all(Base)
        yield app


@pytest.fixture
async def erp_client(erp_app) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=erp_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://erp") as client:
        yield client


@pytest.fixture
async def mock_oa_client(mock_settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_mock_app(mock_settings)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://mock-oa") as client:
            yield client
