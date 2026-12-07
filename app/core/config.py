from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuração do ERP (variáveis com prefixo ERP_ ou arquivo .env)."""

    model_config = SettingsConfigDict(env_prefix="ERP_", env_file=".env", extra="ignore")

    app_name: str = "ERP Open Delivery"
    environment: str = "dev"
    database_url: str = "sqlite+aiosqlite:///./data/erp.db"
    sql_echo: bool = False

    # URL pública do ERP, usada para montar as URLs informadas à OA
    # (GET /v1/merchant e webhook /v1/newEvent).
    public_base_url: str = "http://localhost:8000"

    # Liga os workers em segundo plano: polling de pedidos e reenvio de ações com falha.
    polling_enabled: bool = True
    polling_interval_seconds: int = 30
    reenvio_intervalo_seconds: int = 15

    # Acesso à interface /admin (login de usuário e senha) e ao /erp (token de administrador).
    # Sem essas variáveis, /admin e /erp recusam o acesso: não há usuário nem senha padrão.
    # Hash da senha: `uv run python scripts/gerar_hash_admin.py`.
    admin_usuario: str | None = Field(
        default=None, validation_alias=AliasChoices("ADMIN_USUARIO", "admin_usuario")
    )
    admin_senha_hash: str | None = Field(
        default=None, validation_alias=AliasChoices("ADMIN_SENHA_HASH", "admin_senha_hash")
    )
    admin_token: str | None = Field(
        default=None, validation_alias=AliasChoices("ERP_ADMIN_TOKEN", "admin_token")
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
