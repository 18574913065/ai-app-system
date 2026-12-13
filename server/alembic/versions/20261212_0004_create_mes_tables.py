"""create MES work order, tool call and audit tables

Revision ID: 20261212_0004
Revises: 20261212_0003
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0004"
down_revision: str | None = "20261212_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    json_variant = sa.JSON().with_variant(
        postgresql.JSONB(astext_type=sa.Text()), "postgresql"
    )
    op.create_table(
        "mes_work_orders",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("work_order_no", sa.String(length=32), nullable=False),
        sa.Column("product_code", sa.String(length=64), nullable=False),
        sa.Column("product_name", sa.String(length=128), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("production_line", sa.String(length=64), nullable=True),
        sa.Column("planned_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assignee_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("remark", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["assignee_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("work_order_no"),
    )
    op.create_index(
        op.f("ix_mes_work_orders_work_order_no"),
        "mes_work_orders",
        ["work_order_no"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mes_work_orders_product_code"),
        "mes_work_orders",
        ["product_code"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mes_work_orders_status"),
        "mes_work_orders",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mes_work_orders_assignee_id"),
        "mes_work_orders",
        ["assignee_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_mes_work_orders_created_by"),
        "mes_work_orders",
        ["created_by"],
        unique=False,
    )
    op.create_index(
        "ix_mes_work_orders_line_planned_start",
        "mes_work_orders",
        ["production_line", "planned_start"],
        unique=False,
    )

    op.create_table(
        "tool_calls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(length=32), nullable=False),
        sa.Column("tool_call_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("args", json_variant, nullable=True),
        sa.Column("result", json_variant, nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_tool_calls_run_id"),
        "tool_calls",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_tool_calls_name"), "tool_calls", ["name"], unique=False
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("resource", sa.String(length=32), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=True),
        sa.Column("detail", json_variant, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_audit_logs_user_id"),
        "audit_logs",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_audit_logs_action"),
        "audit_logs",
        ["action"],
        unique=False,
    )
    op.create_index(
        op.f("ix_audit_logs_resource"),
        "audit_logs",
        ["resource"],
        unique=False,
    )
    op.create_index(
        op.f("ix_audit_logs_created_at"),
        "audit_logs",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_audit_logs_created_at"), table_name="audit_logs"
    )
    op.drop_index(op.f("ix_audit_logs_resource"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_action"), table_name="audit_logs")
    op.drop_index(op.f("ix_audit_logs_user_id"), table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index(op.f("ix_tool_calls_name"), table_name="tool_calls")
    op.drop_index(op.f("ix_tool_calls_run_id"), table_name="tool_calls")
    op.drop_table("tool_calls")

    op.drop_index(
        "ix_mes_work_orders_line_planned_start",
        table_name="mes_work_orders",
    )
    op.drop_index(
        op.f("ix_mes_work_orders_created_by"), table_name="mes_work_orders"
    )
    op.drop_index(
        op.f("ix_mes_work_orders_assignee_id"), table_name="mes_work_orders"
    )
    op.drop_index(
        op.f("ix_mes_work_orders_status"), table_name="mes_work_orders"
    )
    op.drop_index(
        op.f("ix_mes_work_orders_product_code"), table_name="mes_work_orders"
    )
    op.drop_index(
        op.f("ix_mes_work_orders_work_order_no"), table_name="mes_work_orders"
    )
    op.drop_table("mes_work_orders")
