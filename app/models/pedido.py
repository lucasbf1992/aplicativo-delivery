"""Pedidos recebidos da OA: eventos (dedupe por eventId) e o pedido completo, como a OA enviou."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PedidoEventoRow(Base):
    """Um evento por `eventId`: a chave primária impede gravar o mesmo evento duas vezes."""

    __tablename__ = "pedido_eventos"

    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    vinculo_id: Mapped[str] = mapped_column(
        ForeignKey("merchant_integrations.id", ondelete="CASCADE"), index=True
    )
    order_id: Mapped[str] = mapped_column(String(100), index=True)
    event_type: Mapped[str] = mapped_column(String(60))
    recebido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PedidoRow(Base):
    """Pedido completo (GET /v1/orders/{id}) guardado como veio da OA."""

    __tablename__ = "pedidos"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    vinculo_id: Mapped[str] = mapped_column(
        ForeignKey("merchant_integrations.id", ondelete="CASCADE"), index=True
    )
    dados: Mapped[dict] = mapped_column(JSON)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
