"""create equipment maintenance logs

Revision ID: 20261213_0006
Revises: 20261213_0005
Create Date: 2026-12-13
"""

from alembic import op
import sqlalchemy as sa

revision = "20261213_0006"
down_revision = "20261213_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mes_equipment_maintenance_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "equipment_id",
            sa.Integer(),
            sa.ForeignKey("mes_equipments.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("equipment_no", sa.String(32), nullable=False),
        sa.Column(
            "start_time",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "end_time",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("mes_equipment_maintenance_logs")
