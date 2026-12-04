from datetime import datetime

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class MockBase(DeclarativeBase):
    """Base separada: o mock OA tem banco próprio, independente do ERP."""


class MockClienteRow(MockBase):
    """Credencial OAuth emitida pela OA para um merchant (uma por merchant, como na spec)."""

    __tablename__ = "mock_clientes"

    client_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    client_secret: Mapped[str] = mapped_column(String(500))
    merchant_id: Mapped[str] = mapped_column(String(100))


class MockTokenRow(MockBase):
    __tablename__ = "mock_tokens"

    access_token: Mapped[str] = mapped_column(String(200), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MockMerchantRow(MockBase):
    """O que a OA sabe de um merchant depois do onboarding e das leituras do ERP."""

    __tablename__ = "mock_merchants"

    merchant_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    oa_merchant_id: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    api_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ultima_leitura_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    ultimo_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    ultimo_info: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ultimo_last_update: Mapped[str | None] = mapped_column(String(40), nullable=True)
    ultimo_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
