from sqlalchemy.orm import DeclarativeBase


class MockBase(DeclarativeBase):
    """Base separada: o mock OA tem banco próprio, independente do ERP."""
