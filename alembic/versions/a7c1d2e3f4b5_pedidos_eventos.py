"""pedidos e eventos recebidos da OA

Revision ID: a7c1d2e3f4b5
Revises: 34b68cbd92cd
Create Date: 2026-12-05 13:10:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a7c1d2e3f4b5"
down_revision: Union[str, None] = "34b68cbd92cd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pedido_eventos",
        sa.Column("event_id", sa.String(length=100), primary_key=True),
        sa.Column(
            "vinculo_id",
            sa.String(length=36),
            sa.ForeignKey("merchant_integrations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("order_id", sa.String(length=100), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("recebido_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pedido_eventos_vinculo_id", "pedido_eventos", ["vinculo_id"])
    op.create_index("ix_pedido_eventos_order_id", "pedido_eventos", ["order_id"])
    op.create_table(
        "pedidos",
        sa.Column("id", sa.String(length=100), primary_key=True),
        sa.Column(
            "vinculo_id",
            sa.String(length=36),
            sa.ForeignKey("merchant_integrations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("dados", sa.JSON(), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pedidos_vinculo_id", "pedidos", ["vinculo_id"])


def downgrade() -> None:
    op.drop_index("ix_pedidos_vinculo_id", table_name="pedidos")
    op.drop_table("pedidos")
    op.drop_index("ix_pedido_eventos_order_id", table_name="pedido_eventos")
    op.drop_index("ix_pedido_eventos_vinculo_id", table_name="pedido_eventos")
    op.drop_table("pedido_eventos")
