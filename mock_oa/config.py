from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class MockSettings(BaseSettings):
    """Configuração do simulador de Ordering Application (prefixo MOCK_OA_)."""

    model_config = SettingsConfigDict(env_prefix="MOCK_OA_", env_file=".env", extra="ignore")

    app_name: str = "Mock Ordering Application"
    database_url: str = "sqlite+aiosqlite:///./data/mock_oa.db"
    sql_echo: bool = False
    app_id: str = "mock-oa"


@lru_cache
def get_mock_settings() -> MockSettings:
    return MockSettings()
