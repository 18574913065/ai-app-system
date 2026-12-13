"""add production log and equipment tables

Revision ID: 20261213_0005
Revises: 20261212_0004
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261213_0005"
down_revision: str | None = "20261212_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "mes_equipments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("equipment_no", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("production_line", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("remark", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("equipment_no"),
    )
    op.create_index(
        op.f("ix_mes_equipments_equipment_no"),
        "mes_equipments",
        ["equipment_no"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mes_equipments_status"),
        "mes_equipments",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_mes_equipments_production_line",
        "mes_equipments",
        ["production_line"],
        unique=False,
    )

    op.add_column(
        "mes_work_orders",
        sa.Column("equipment_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_mes_work_orders_equipment_id",
        "mes_work_orders",
        "mes_equipments",
        ["equipment_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_mes_work_orders_equipment_id",
        "mes_work_orders",
        ["equipment_id"],
        unique=False,
    )

    op.create_table(
        "mes_production_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("work_order_no", sa.String(length=32), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
        sa.Column("reporter_id", sa.Integer(), nullable=False),
        sa.Column("remark", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["work_order_id"], ["mes_work_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["reporter_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_mes_production_logs_work_order_id"),
        "mes_production_logs",
        ["work_order_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mes_production_logs_reporter_id"),
        "mes_production_logs",
        ["reporter_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_mes_production_logs_reporter_id"),
        table_name="mes_production_logs",
    )
    op.drop_index(
        op.f("ix_mes_production_logs_work_order_id"),
        table_name="mes_production_logs",
    )
    op.drop_table("mes_production_logs")

    op.drop_index(
        "ix_mes_work_orders_equipment_id", table_name="mes_work_orders"
    )
    op.drop_constraint(
        "fk_mes_work_orders_equipment_id", "mes_work_orders", type_="foreignkey"
    )
    op.drop_column("mes_work_orders", "equipment_id")

    op.drop_index(
        "ix_mes_equipments_production_line", table_name="mes_equipments"
    )
    op.drop_index(
        op.f("ix_mes_equipments_status"), table_name="mes_equipments"
    )
    op.drop_index(
        op.f("ix_mes_equipments_equipment_no"), table_name="mes_equipments"
    )
    op.drop_table("mes_equipments")
