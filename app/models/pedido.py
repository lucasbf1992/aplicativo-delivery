"""Pedidos recebidos da OA: eventos (dedupe por eventId) e o pedido completo, como a OA enviou."""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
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
    # WEBHOOK | POLLING
    origem: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Quando o ERP deu ack (só eventos de polling precisam de ack).
    ack_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )


class PedidoRow(Base):
    """Pedido completo (GET /v1/orders/{id}) guardado como veio da OA."""

    __tablename__ = "pedidos"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    vinculo_id: Mapped[str] = mapped_column(
        ForeignKey("merchant_integrations.id", ondelete="CASCADE"), index=True
    )
    dados: Mapped[dict] = mapped_column(JSON)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Colunas de consulta, copiadas do JSON a cada gravação (ver services/pedidos.resumo).
    merchant_id: Mapped[str | None] = mapped_column(String(100), index=True, nullable=True)
    tipo: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str | None] = mapped_column(String(60), index=True, nullable=True)
    criado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AcaoPedidoRow(Base):
    """Log de uma ação ERP → OA sobre um pedido: quantas tentativas, o último erro, se foi aceita.

    Ação com erro temporário da OA fica PENDENTE e é reenviada com backoff (T5.8)."""

    __tablename__ = "order_actions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    pedido_id: Mapped[str] = mapped_column(String(100), index=True)
    acao: Mapped[str] = mapped_column(String(40))
    # PENDENTE | OK | RECUSADA (OA respondeu 4xx) | ESGOTADA (tentativas acabaram)
    # | SUBSTITUIDA (uma ação manual tomou o lugar desta pendente)
    estado: Mapped[str] = mapped_column(String(20), index=True)
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    status_http: Mapped[int | None] = mapped_column(Integer, nullable=True)
    erro: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Corpo enviado, quando a chamada tem corpo (tracking): precisa dele para reenviar.
    corpo: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    proxima_tentativa: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
