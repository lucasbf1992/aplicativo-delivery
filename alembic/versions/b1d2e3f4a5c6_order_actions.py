"""log de ações do pedido (order_actions)

Revision ID: b1d2e3f4a5c6
Revises: a7c1d2e3f4b5
Create Date: 2026-12-07 09:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b1d2e3f4a5c6"
down_revision: Union[str, None] = "a7c1d2e3f4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "order_actions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("pedido_id", sa.String(length=100), nullable=False),
        sa.Column("acao", sa.String(length=40), nullable=False),
        sa.Column("estado", sa.String(length=20), nullable=False),
        sa.Column("tentativas", sa.Integer(), nullable=False),
        sa.Column("status_http", sa.Integer(), nullable=True),
        sa.Column("erro", sa.Text(), nullable=True),
        sa.Column("proxima_tentativa", sa.DateTime(timezone=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_order_actions_pedido_id", "order_actions", ["pedido_id"])
    op.create_index("ix_order_actions_estado", "order_actions", ["estado"])


def downgrade() -> None:
    op.drop_index("ix_order_actions_estado", table_name="order_actions")
    op.drop_index("ix_order_actions_pedido_id", table_name="order_actions")
    op.drop_table("order_actions")
