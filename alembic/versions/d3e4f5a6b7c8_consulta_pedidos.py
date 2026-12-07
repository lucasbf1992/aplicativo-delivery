"""colunas de consulta: pedidos (loja, tipo, status, criação) e eventos (origem, ack)

Revision ID: d3e4f5a6b7c8
Revises: c2d3e4f5a6b7
Create Date: 2026-12-07 11:00:00

Preenche as colunas dos pedidos que já existem a partir do JSON guardado.
"""

from datetime import datetime
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# Mesma lista de app/services/maquina_pedido.py (migração não importa código da aplicação).
CANCELAMENTO_EVENTOS = {
    "CANCELLATION_REQUESTED",
    "CANCELLATION_REQUEST_DENIED",
    "CANCELLED_DENIED",
    "ORDER_CANCELLATION_REQUEST",
}

revision: str = "d3e4f5a6b7c8"
down_revision: Union[str, None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("pedidos") as batch:
        batch.add_column(sa.Column("merchant_id", sa.String(length=100), nullable=True))
        batch.add_column(sa.Column("tipo", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("status", sa.String(length=60), nullable=True))
        batch.add_column(sa.Column("criado_em", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_pedidos_merchant_id", "pedidos", ["merchant_id"])
    op.create_index("ix_pedidos_status", "pedidos", ["status"])
    with op.batch_alter_table("pedido_eventos") as batch:
        batch.add_column(sa.Column("origem", sa.String(length=20), nullable=True))
        batch.add_column(sa.Column("ack_em", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_pedido_eventos_ack_em", "pedido_eventos", ["ack_em"])

    # Preenche os pedidos já gravados (JSON da OA → colunas de consulta).
    conexao = op.get_bind()
    pedidos = sa.table(
        "pedidos",
        sa.column("id", sa.String),
        sa.column("vinculo_id", sa.String),
        sa.column("dados", sa.JSON),
        sa.column("merchant_id", sa.String),
        sa.column("tipo", sa.String),
        sa.column("status", sa.String),
        sa.column("criado_em", sa.DateTime(timezone=True)),
    )
    vinculos = sa.table("merchant_integrations", sa.column("id", sa.String), sa.column("merchant_id", sa.String))
    for linha in conexao.execute(sa.select(pedidos.c.id, pedidos.c.dados, vinculos.c.merchant_id).select_from(
        pedidos.join(vinculos, vinculos.c.id == pedidos.c.vinculo_id)
    )).all():
        dados = linha.dados or {}
        criado = dados.get("createdAt")
        conexao.execute(
            pedidos.update()
            .where(pedidos.c.id == linha.id)
            .values(
                merchant_id=linha.merchant_id,
                tipo=dados.get("type"),
                status=dados.get("lastEvent"),
                criado_em=datetime.fromisoformat(criado.replace("Z", "+00:00")) if criado else None,
            )
        )
    conexao.execute(sa.text("UPDATE pedido_eventos SET origem = 'DESCONHECIDA' WHERE origem IS NULL"))

    # Status de andamento: o último evento que não é de cancelamento (ver maquina_pedido).
    eventos = sa.table(
        "pedido_eventos",
        sa.column("order_id", sa.String),
        sa.column("event_type", sa.String),
        sa.column("recebido_em", sa.DateTime(timezone=True)),
    )
    for linha in conexao.execute(sa.select(pedidos.c.id, pedidos.c.status)).all():
        tipos = [
            e.event_type
            for e in conexao.execute(
                sa.select(eventos.c.event_type)
                .where(eventos.c.order_id == linha.id)
                .order_by(eventos.c.recebido_em)
            ).all()
        ]
        atual = linha.status
        if atual not in CANCELAMENTO_EVENTOS:
            andamento = atual
        else:
            andamento = next(
                (t for t in reversed(tipos) if t not in CANCELAMENTO_EVENTOS), atual
            )
        conexao.execute(pedidos.update().where(pedidos.c.id == linha.id).values(status=andamento))


def downgrade() -> None:
    op.drop_index("ix_pedido_eventos_ack_em", table_name="pedido_eventos")
    with op.batch_alter_table("pedido_eventos") as batch:
        batch.drop_column("ack_em")
        batch.drop_column("origem")
    op.drop_index("ix_pedidos_status", table_name="pedidos")
    op.drop_index("ix_pedidos_merchant_id", table_name="pedidos")
    with op.batch_alter_table("pedidos") as batch:
        batch.drop_column("criado_em")
        batch.drop_column("status")
        batch.drop_column("tipo")
        batch.drop_column("merchant_id")
