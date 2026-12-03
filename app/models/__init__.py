"""Models SQLAlchemy do ERP. Importe aqui cada módulo novo para o Alembic enxergar."""

from app.core.database import Base

__all__ = ["Base"]
