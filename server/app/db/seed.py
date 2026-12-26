from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.permissions import OPERATOR_BASELINE_PERMISSIONS, PERMISSION_TREE
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import PermissionPoint, Role, User

ROLE_SEEDS: tuple[dict, ...] = (
    {
        "code": "admin",
        "name": "管理员",
        "description": "拥有系统全部功能与数据权限",
        "permissions": ["*:*:*"],
        "data_scope": "all",
    },
    {
        "code": "mes_manager",
        "name": "生产主管",
        "description": "管理 MES 生产工单与设备台账，查看全部数据",
        "permissions": [
            "ai:chat:use",
            "mes:workorder:view",
            "mes:workorder:create",
            "mes:workorder:edit",
            "mes:workorder:status",
            "mes:equipment:view",
            "mes:equipment:create",
            "mes:equipment:edit",
            "mes:report:view",
            "mes:report:create",
        ],
        "data_scope": "all",
    },
    {
        "code": "operator",
        "name": "操作工",
        "description": "查看工单与设备，对本人负责的工单报工",
        "permissions": list(OPERATOR_BASELINE_PERMISSIONS),
        "data_scope": "own_or_assigned",
    },
    {
        "code": "viewer",
        "name": "只读访客",
        "description": "只读查看工单、设备与报工数据",
        "permissions": [
            "mes:workorder:view",
            "mes:equipment:view",
            "mes:report:view",
        ],
        "data_scope": "all",
    },
    {
        "code": "knowledge_admin",
        "name": "知识库管理员",
        "description": "使用 AI 工作台并维护知识库文档",
        "permissions": [
            "ai:chat:use",
            "ai:knowledge:view",
            "ai:knowledge:manage",
        ],
        "data_scope": "all",
    },
    {
        "code": "common",
        "name": "普通用户",
        "description": "兼容历史种子账号，权限基线同操作工",
        "permissions": list(OPERATOR_BASELINE_PERMISSIONS),
        "data_scope": "own_or_assigned",
    },
)


async def seed_permission_points() -> None:
    """按权限点树同步目录/菜单/按钮，已有节点只更新名称与排序。"""
    async with SessionLocal() as session:
        existing = list((await session.execute(select(PermissionPoint))).scalars())
        index = {
            (point.parent_id, point.code or point.name): point for point in existing
        }
        changed = False

        async def sync(nodes: tuple[dict, ...], parent_id: int | None) -> None:
            nonlocal changed
            for order, node in enumerate(nodes, start=1):
                key = (parent_id, node.get("code") or node["name"])
                point = index.get(key)
                if point is None:
                    point = PermissionPoint(
                        parent_id=parent_id,
                        type=node["type"],
                        name=node["name"],
                        code=node.get("code"),
                        sort=order,
                        enabled=True,
                    )
                    session.add(point)
                    await session.flush()
                    index[key] = point
                    changed = True
                elif (
                    point.type != node["type"]
                    or point.name != node["name"]
                    or point.sort != order
                    or not point.enabled
                ):
                    point.type = node["type"]
                    point.name = node["name"]
                    point.sort = order
                    point.enabled = True
                    changed = True
                await sync(node.get("children", ()), point.id)

        await sync(PERMISSION_TREE, None)
        if changed:
            await session.commit()


async def seed_roles() -> None:
    """Ensure built-in roles exist without touching existing account roles."""
    async with SessionLocal() as session:
        result = await session.execute(select(Role))
        existing = {role.code: role for role in result.scalars().all()}
        missing = [
            Role(
                code=seed["code"],
                name=seed["name"],
                description=seed["description"],
                permissions=list(seed["permissions"]),
                data_scope=seed["data_scope"],
            )
            for seed in ROLE_SEEDS
            if seed["code"] not in existing
        ]
        admin_role = existing.get("admin")
        if admin_role is not None:
            admin_role.permissions = ["*:*:*"]
            admin_role.data_scope = "all"
        if missing:
            session.add_all(missing)
        if missing or admin_role is not None:
            await session.commit()


async def seed_users() -> None:
    """Only initialize accounts for a completely empty user table."""
    settings = get_settings()
    async with SessionLocal() as session:
        user_count = await session.scalar(select(func.count(User.id)))
        if user_count:
            return
        session.add_all(
            [
                User(
                    username=settings.admin_username,
                    password_hash=hash_password(settings.admin_password),
                    nickname="管理员",
                    avatar="",
                    roles=["admin"],
                    permissions=["*:*:*"],
                ),
                User(
                    username=settings.common_username,
                    password_hash=hash_password(settings.common_password),
                    nickname="普通用户",
                    avatar="",
                    roles=["common"],
                    permissions=list(OPERATOR_BASELINE_PERMISSIONS),
                ),
            ]
        )
        await session.commit()
