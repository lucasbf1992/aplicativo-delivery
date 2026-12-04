"""chave de API por vínculo com OA

Revision ID: 34b68cbd92cd
Revises: 68fcbd648061
Create Date: 2026-12-04 13:00:00

Cada vínculo merchant × OA ganha a própria API key (só o hash). Assim o onboarding de uma OA não
invalida a chave que outra OA já usa.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "34b68cbd92cd"
down_revision: Union[str, None] = "68fcbd648061"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("merchant_integrations") as batch:
        batch.add_column(sa.Column("api_key_hash", sa.String(length=64), nullable=True))
        batch.create_unique_constraint("uq_merchant_integrations_api_key_hash", ["api_key_hash"])


def downgrade() -> None:
    with op.batch_alter_table("merchant_integrations") as batch:
        batch.drop_constraint("uq_merchant_integrations_api_key_hash", type_="unique")
        batch.drop_column("api_key_hash")
