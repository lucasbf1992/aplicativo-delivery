"""Integrações com Ordering Applications (OA): a OA, o vínculo merchant × OA e o token em cache.

Decisão (registrada em PLANO.md, seção 6): a spec exige uma credencial OAuth por merchant, então
`client_id` e `client_secret` ficam no vínculo, não na integração. O `client_secret` é guardado
em texto puro porque o cliente OAuth precisa dele; nunca sai em respostas da API.
"""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class IntegrationRow(Base):
    __tablename__ = "integrations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    nome: Mapped[str] = mapped_column(String(100))
    base_url: Mapped[str] = mapped_column(String(300))
    app_id: Mapped[str] = mapped_column(String(100))
    polling_ativo: Mapped[bool] = mapped_column(Boolean, default=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MerchantIntegrationRow(Base):
    __tablename__ = "merchant_integrations"
    __table_args__ = (UniqueConstraint("merchant_id", "integration_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(
        ForeignKey("merchants.id", ondelete="CASCADE"), index=True
    )
    integration_id: Mapped[str] = mapped_column(
        ForeignKey("integrations.id", ondelete="CASCADE"), index=True
    )
    client_id: Mapped[str] = mapped_column(String(200))
    client_secret: Mapped[str] = mapped_column(String(500))
    # Hash da API key que esta OA usa em GET /v1/merchant. Cada OA tem a sua, para que o
    # onboarding de uma não derrube o acesso das outras.
    api_key_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    # orderingAppMerchantId devolvido pela OA no onboarding.
    oa_merchant_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # PENDENTE | OK | FALHOU
    onboarding_status: Mapped[str] = mapped_column(String(20))
    onboarding_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    onboarding_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Último aviso de cardápio (menuUpdated): OK | FALHOU
    menu_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    menu_erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    menu_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Última resposta de GET /v1/merchantStatus, guardada como veio da OA.
    status_oa: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status_oa_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OATokenRow(Base):
    """Token client_credentials em cache, um por vínculo."""

    __tablename__ = "oa_tokens"

    vinculo_id: Mapped[str] = mapped_column(
        ForeignKey("merchant_integrations.id", ondelete="CASCADE"), primary_key=True
    )
    access_token: Mapped[str] = mapped_column(String(2000))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
