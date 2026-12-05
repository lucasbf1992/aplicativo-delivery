"""Models SQLAlchemy do ERP. Importe aqui cada módulo novo para o Alembic enxergar."""

from app.core.database import Base
from app.models import catalog, integration, merchant, pedido

__all__ = ["Base", "catalog", "integration", "merchant", "pedido"]
