"""Tabelas do merchant: cabeçalho, serviços e horários de serviço.

Convenção do catálogo (também em app/models/catalog.py):
- `id` é o ID Open Delivery do objeto (chave primária, único no sistema);
- `merchant_id` aponta para o merchant dono; apagar o merchant apaga tudo junto;
- `position` guarda a ordem da lista na spec, para o GET devolver na mesma ordem;
- `status` é coluna só quando o objeto tem campo de status (facilita filtros);
- `data` guarda o objeto completo no formato da spec, sem os filhos que têm tabela própria.
"""

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MerchantRow(Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    status: Mapped[str] = mapped_column(String(20))
    ttl: Mapped[int] = mapped_column(Integer)
    # lastUpdate da spec, sempre em UTC.
    last_update: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # basicInfo inteiro (nome, CNPJ, endereço, contatos, imagens...).
    basic_info: Mapped[dict] = mapped_column(JSON)
    # Só o hash SHA-256 da API key; a chave em claro é mostrada uma vez ao gerar.
    api_key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ServiceRow(Base):
    __tablename__ = "services"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(
        ForeignKey("merchants.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    data: Mapped[dict] = mapped_column(JSON)


class ServiceHoursRow(Base):
    """serviceHours de um serviço (relação 1:1, a spec tem um objeto por serviço)."""

    __tablename__ = "service_hours"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(
        ForeignKey("merchants.id", ondelete="CASCADE"), index=True
    )
    service_id: Mapped[str] = mapped_column(
        ForeignKey("services.id", ondelete="CASCADE"), unique=True
    )
    position: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)
