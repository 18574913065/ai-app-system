"""create permission points tree

Revision ID: 20261224_0009
Revises: 20261222_0008
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0009"
down_revision: str | None = "20261222_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PERMISSION_TREE = (
    {
        "type": "directory",
        "name": "AI 智能体",
        "children": (
            {
                "type": "menu",
                "name": "AI 工作台",
                "code": "ai:chat:use",
                "children": (),
            },
            {
                "type": "menu",
                "name": "知识库管理",
                "code": "ai:knowledge:view",
                "children": (
                    {
                        "type": "button",
                        "name": "知识库维护",
                        "code": "ai:knowledge:manage",
                    },
                ),
            },
        ),
    },
    {
        "type": "directory",
        "name": "生产管理",
        "children": (
            {
                "type": "menu",
                "name": "生产工单",
                "code": "mes:workorder:view",
                "children": (
                    {"type": "button", "name": "新建工单", "code": "mes:workorder:create"},
                    {"type": "button", "name": "编辑工单", "code": "mes:workorder:edit"},
                    {"type": "button", "name": "状态流转", "code": "mes:workorder:status"},
                    {"type": "button", "name": "删除工单", "code": "mes:workorder:delete"},
                ),
            },
            {
                "type": "menu",
                "name": "设备台账",
                "code": "mes:equipment:view",
                "children": (
                    {"type": "button", "name": "新增设备", "code": "mes:equipment:create"},
                    {"type": "button", "name": "编辑设备", "code": "mes:equipment:edit"},
                    {"type": "button", "name": "删除设备", "code": "mes:equipment:delete"},
                ),
            },
            {
                "type": "menu",
                "name": "生产报工",
                "code": "mes:report:view",
                "children": (
                    {"type": "button", "name": "提交报工", "code": "mes:report:create"},
                ),
            },
        ),
    },
    {
        "type": "directory",
        "name": "系统管理",
        "children": (
            {
                "type": "menu",
                "name": "角色管理",
                "code": "system:role:view",
                "children": (
                    {"type": "button", "name": "角色维护", "code": "system:role:manage"},
                ),
            },
            {
                "type": "menu",
                "name": "用户管理",
                "code": "system:user:view",
                "children": (
                    {"type": "button", "name": "用户维护", "code": "system:user:manage"},
                ),
            },
        ),
    },
)


def _insert_nodes(bind, table, nodes, parent_id=None) -> None:
    for order, node in enumerate(nodes, start=1):
        result = bind.execute(
            table.insert().values(
                parent_id=parent_id,
                type=node["type"],
                name=node["name"],
                code=node.get("code"),
                sort=order,
                enabled=True,
            )
        )
        _insert_nodes(
            bind, table, node.get("children", ()), result.inserted_primary_key[0]
        )


def upgrade() -> None:
    op.create_table(
        "permission_points",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "parent_id",
            sa.Integer(),
            sa.ForeignKey("permission_points.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=True, unique=True),
        sa.Column("sort", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
    )
    op.create_index(
        "ix_permission_points_parent_id", "permission_points", ["parent_id"]
    )

    meta = sa.MetaData()
    table = sa.Table(
        "permission_points",
        meta,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("parent_id", sa.Integer),
        sa.Column("type", sa.String),
        sa.Column("name", sa.String),
        sa.Column("code", sa.String),
        sa.Column("sort", sa.Integer),
        sa.Column("enabled", sa.Boolean),
    )
    _insert_nodes(op.get_bind(), table, PERMISSION_TREE)


def downgrade() -> None:
    op.drop_index("ix_permission_points_parent_id", table_name="permission_points")
    op.drop_table("permission_points")
