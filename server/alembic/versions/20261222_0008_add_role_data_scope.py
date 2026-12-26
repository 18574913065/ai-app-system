"""add role data scope and normalize permission codes

Revision ID: 20261222_0008
Revises: 20261222_0007
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261222_0008"
down_revision: str | None = "20261222_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OPERATOR_BASELINE = [
    "ai:chat:use",
    "mes:workorder:view",
    "mes:equipment:view",
    "mes:report:view",
    "mes:report:create",
]
LEGACY_ALIASES = {
    "ai:mes:read": [
        "mes:workorder:view",
        "mes:equipment:view",
        "mes:report:view",
    ],
    "mes:workorder:manage": [
        "mes:workorder:view",
        "mes:workorder:create",
        "mes:workorder:edit",
        "mes:workorder:status",
        "mes:workorder:delete",
    ],
    "mes:equipment:manage": [
        "mes:equipment:view",
        "mes:equipment:create",
        "mes:equipment:edit",
        "mes:equipment:delete",
    ],
    "ai:knowledge:manage": ["ai:knowledge:view", "ai:knowledge:manage"],
    "system:role:manage": ["system:role:view", "system:role:manage"],
    "system:user:manage": ["system:user:view", "system:user:manage"],
}
IMPLIES = {
    "ai:knowledge:manage": ["ai:knowledge:view"],
    "system:role:manage": ["system:role:view"],
    "system:user:manage": ["system:user:view"],
}
STD_DATA_SCOPE_ALL = {"admin", "mes_manager", "viewer", "knowledge_admin"}


def expand(codes: list[str] | None) -> list[str]:
    result: set[str] = set()
    for code in codes or []:
        if code == "*:*:*":
            return ["*:*:*"]
        if code in LEGACY_ALIASES:
            result.update(LEGACY_ALIASES[code])
        else:
            result.add(code)
    for code in list(result):
        result.update(IMPLIES.get(code, []))
    return sorted(result)


def upgrade() -> None:
    json_variant = sa.JSON().with_variant(
        postgresql.JSONB(astext_type=sa.Text()), "postgresql"
    )
    op.add_column(
        "roles",
        sa.Column(
            "data_scope",
            sa.String(length=16),
            nullable=False,
            server_default="own_or_assigned",
        ),
    )

    bind = op.get_bind()
    meta = sa.MetaData()
    roles_table = sa.Table(
        "roles",
        meta,
        sa.Column("id", sa.Integer),
        sa.Column("code", sa.String),
        sa.Column("permissions", json_variant),
        sa.Column("data_scope", sa.String),
    )
    rows = bind.execute(sa.select(roles_table)).mappings().all()
    role_permissions: dict[str, list[str]] = {}
    for row in rows:
        code = row["code"]
        permissions = expand(row["permissions"] or [])
        if code == "admin":
            permissions = ["*:*:*"]
        elif code == "common":
            permissions = sorted(set(permissions) | set(OPERATOR_BASELINE))
        data_scope = "all" if code in STD_DATA_SCOPE_ALL else "own_or_assigned"
        role_permissions[code] = permissions
        bind.execute(
            roles_table.update()
            .where(roles_table.c.id == row["id"])
            .values(permissions=permissions, data_scope=data_scope)
        )

    users_table = sa.Table(
        "users",
        meta,
        sa.Column("id", sa.Integer),
        sa.Column("roles", json_variant),
        sa.Column("permissions", json_variant),
    )
    users = bind.execute(sa.select(users_table)).mappings().all()
    for user in users:
        effective: set[str] = set()
        if "admin" in (user["roles"] or []):
            effective = {"*:*:*"}
        else:
            for code in user["roles"] or []:
                effective.update(role_permissions.get(code, []))
        bind.execute(
            users_table.update()
            .where(users_table.c.id == user["id"])
            .values(permissions=sorted(effective))
        )


def downgrade() -> None:
    op.drop_column("roles", "data_scope")
