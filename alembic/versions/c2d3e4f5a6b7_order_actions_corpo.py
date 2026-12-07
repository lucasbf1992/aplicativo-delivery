"""corpo do envio em order_actions (tracking precisa dele para reenvio)

Revision ID: c2d3e4f5a6b7
Revises: b1d2e3f4a5c6
Create Date: 2026-12-07 10:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c2d3e4f5a6b7"
down_revision: Union[str, None] = "b1d2e3f4a5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("order_actions") as batch:
        batch.add_column(sa.Column("corpo", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("order_actions") as batch:
        batch.drop_column("corpo")
