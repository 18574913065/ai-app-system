from collections import Counter

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import (
    LEGACY_PERMISSION_ALIASES,
    WILDCARD_PERMISSION,
    expand_permissions,
)
from app.core.security import hash_password, utc_now
from app.models.user import PermissionPoint, RefreshToken, Role, User
from app.schemas.system import (
    RoleCreate,
    RoleOut,
    RoleUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)


class RoleNotFoundError(LookupError):
    """角色不存在。"""


class RoleConflictError(RuntimeError):
    """角色编码冲突或内置角色受保护。"""


class RoleValidationError(ValueError):
    """角色参数不合法。"""


class UserNotFoundError(LookupError):
    """用户不存在。"""


class UserConflictError(RuntimeError):
    """用户冲突或管理员保护。"""


class UserValidationError(ValueError):
    """用户参数不合法。"""


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def _normalize_role_permissions(
    session: AsyncSession, codes: list[str], *, role_code: str
) -> list[str]:
    """以权限点表校验角色权限码，并补齐按钮隐含的所属菜单访问权限。"""
    cleaned = [str(code).strip() for code in codes if str(code).strip()]
    if WILDCARD_PERMISSION in cleaned:
        if role_code != "admin":
            raise RoleValidationError("仅内置管理员角色可拥有全部权限")
        return [WILDCARD_PERMISSION]
    points = list((await session.execute(select(PermissionPoint))).scalars())
    by_code = {point.code: point for point in points if point.code}
    by_id = {point.id: point for point in points}
    expanded: set[str] = set()
    unknown: list[str] = []
    for code in cleaned:
        if code in LEGACY_PERMISSION_ALIASES:
            expanded.update(LEGACY_PERMISSION_ALIASES[code])
        elif code in by_code:
            expanded.add(code)
        else:
            unknown.append(code)
    if unknown:
        raise RoleValidationError(f"未知权限码：{', '.join(sorted(set(unknown)))}")
    for code in list(expanded):
        point = by_code.get(code)
        parent = by_id.get(point.parent_id) if point else None
        if parent is not None and parent.type == "menu" and parent.code:
            expanded.add(parent.code)
    enabled_codes = {code for code, point in by_code.items() if point.enabled}
    return sorted(code for code in expanded if code in enabled_codes)


async def list_permission_tree(session: AsyncSession) -> list[dict]:
    """返回启用中的权限点树：目录 → 菜单 → 按钮。"""
    result = await session.execute(
        select(PermissionPoint)
        .where(PermissionPoint.enabled.is_(True))
        .order_by(PermissionPoint.sort, PermissionPoint.id)
    )
    points = list(result.scalars().all())
    nodes = {
        point.id: {
            "id": point.id,
            "type": point.type,
            "name": point.name,
            "code": point.code,
            "children": [],
        }
        for point in points
    }
    roots: list[dict] = []
    for point in points:
        parent = nodes.get(point.parent_id) if point.parent_id else None
        if parent is not None:
            parent["children"].append(nodes[point.id])
        else:
            roots.append(nodes[point.id])
    return roots


async def role_permissions(
    session: AsyncSession, role_codes: list[str]
) -> list[str]:
    """按启用角色合并并展开权限；admin 角色固定为通配权限。"""
    if not role_codes:
        return []
    result = await session.execute(
        select(Role).where(Role.code.in_(role_codes), Role.enabled.is_(True))
    )
    roles = list(result.scalars().all())
    if any(role.code == "admin" for role in roles):
        return [WILDCARD_PERMISSION]
    permissions: set[str] = set()
    for role in roles:
        permissions.update(expand_permissions(role.permissions or []))
    return sorted(permissions)


async def effective_permissions(
    session: AsyncSession, user: User
) -> list[str]:
    if "admin" in (user.roles or []):
        return [WILDCARD_PERMISSION]
    return await role_permissions(session, list(user.roles or []))


async def effective_data_scope(session: AsyncSession, user: User) -> str:
    """取启用角色中的最大数据范围；admin/通配权限始终为 all。"""
    if "admin" in (user.roles or []):
        return "all"
    permissions = await role_permissions(session, list(user.roles or []))
    if WILDCARD_PERMISSION in permissions:
        return "all"
    if not user.roles:
        return "own_or_assigned"
    result = await session.execute(
        select(Role.data_scope).where(
            Role.code.in_(list(user.roles or [])),
            Role.enabled.is_(True),
        )
    )
    scopes = set(result.scalars().all())
    return "all" if "all" in scopes else "own_or_assigned"


async def _validate_roles(session: AsyncSession, role_codes: list[str]) -> None:
    if not role_codes:
        raise UserValidationError("至少选择一个角色")
    result = await session.execute(
        select(Role.code).where(Role.code.in_(role_codes))
    )
    existing = set(result.scalars().all())
    missing = [code for code in role_codes if code not in existing]
    if missing:
        raise UserValidationError(f"角色不存在：{', '.join(missing)}")


def _role_out(role: Role, user_count: int) -> RoleOut:
    return RoleOut(
        id=role.id,
        code=role.code,
        name=role.name,
        description=role.description,
        permissions=list(role.permissions or []),
        data_scope=role.data_scope,
        enabled=role.enabled,
        user_count=user_count,
        created_at=role.created_at,
        updated_at=role.updated_at,
    )


async def list_roles(
    session: AsyncSession,
    *,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 10,
) -> tuple[list[RoleOut], int]:
    statement = select(Role)
    if keyword and keyword.strip():
        pattern = f"%{escape_like(keyword.strip())}%"
        statement = statement.where(
            or_(
                Role.code.ilike(pattern, escape="\\"),
                Role.name.ilike(pattern, escape="\\"),
            )
        )
    total = await session.scalar(
        select(func.count()).select_from(statement.subquery())
    )
    result = await session.execute(
        statement.order_by(Role.id).offset((page - 1) * page_size).limit(page_size)
    )
    roles = list(result.scalars().all())
    all_role_lists = (await session.execute(select(User.roles))).scalars().all()
    counts = Counter(
        code
        for role_list in all_role_lists
        for code in (role_list or [])
    )
    return [_role_out(role, counts.get(role.code, 0)) for role in roles], total or 0


async def create_role(session: AsyncSession, payload: RoleCreate) -> RoleOut:
    exists = await session.scalar(select(Role.id).where(Role.code == payload.code))
    if exists is not None:
        raise RoleConflictError("角色编码已存在")
    permissions = await _normalize_role_permissions(
        session, payload.permissions, role_code=payload.code
    )
    role = Role(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        permissions=permissions,
        data_scope=payload.data_scope,
        enabled=payload.enabled,
    )
    session.add(role)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise RoleConflictError("角色编码已存在") from exc
    await session.refresh(role)
    return _role_out(role, 0)


async def update_role(
    session: AsyncSession, role_id: int, payload: RoleUpdate
) -> RoleOut:
    role = await session.get(Role, role_id)
    if role is None:
        raise RoleNotFoundError("角色不存在")
    data = payload.model_dump(exclude_unset=True)
    if data.get("permissions") is not None:
        normalized = await _normalize_role_permissions(
            session, data["permissions"], role_code=role.code
        )
        if role.code == "admin" and normalized != [WILDCARD_PERMISSION]:
            raise RoleConflictError("内置管理员角色权限不可修改")
        data["permissions"] = normalized
    if role.code == "admin":
        if data.get("enabled") is False:
            raise RoleConflictError("内置管理员角色不可禁用")
        if data.get("data_scope") not in (None, "all"):
            raise RoleConflictError("内置管理员角色数据范围必须为全部")
        data["data_scope"] = "all"
    for field, value in data.items():
        if value is not None:
            setattr(role, field, value)
    await session.commit()
    await session.refresh(role)
    user_count = sum(
        1
        for role_list in (await session.execute(select(User.roles))).scalars().all()
        if role.code in (role_list or [])
    )
    return _role_out(role, user_count)


async def delete_role(session: AsyncSession, role_id: int) -> None:
    role = await session.get(Role, role_id)
    if role is None:
        raise RoleNotFoundError("角色不存在")
    if role.code == "admin":
        raise RoleConflictError("内置管理员角色不可删除")
    assigned = any(
        role.code in (role_list or [])
        for role_list in (await session.execute(select(User.roles))).scalars().all()
    )
    if assigned:
        raise RoleConflictError("该角色已分配给用户，无法删除")
    await session.delete(role)
    await session.commit()


async def _revoke_tokens(session: AsyncSession, user_id: int) -> None:
    result = await session.execute(
        select(RefreshToken).where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        )
    )
    now = utc_now()
    for token in result.scalars().all():
        token.revoked_at = now


async def _other_active_admins(
    session: AsyncSession, exclude_user_id: int
) -> int:
    result = await session.execute(select(User))
    return sum(
        1
        for user in result.scalars().all()
        if user.id != exclude_user_id
        and user.is_active
        and "admin" in (user.roles or [])
    )


async def list_users(
    session: AsyncSession,
    *,
    keyword: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 10,
) -> tuple[list[UserOut], int]:
    statement = select(User)
    if keyword and keyword.strip():
        pattern = f"%{escape_like(keyword.strip())}%"
        statement = statement.where(
            or_(
                User.username.ilike(pattern, escape="\\"),
                User.nickname.ilike(pattern, escape="\\"),
            )
        )
    if is_active is not None:
        statement = statement.where(User.is_active == is_active)
    result = await session.execute(statement.order_by(User.id))
    users = [
        user
        for user in result.scalars().all()
        if not role or role in (user.roles or [])
    ]
    total = len(users)
    start = (page - 1) * page_size
    return [
        UserOut.model_validate(user) for user in users[start : start + page_size]
    ], total


async def create_user(session: AsyncSession, payload: UserCreate) -> UserOut:
    exists = await session.scalar(
        select(User.id).where(User.username == payload.username)
    )
    if exists is not None:
        raise UserConflictError("用户名已存在")
    await _validate_roles(session, payload.roles)
    permissions = await role_permissions(session, payload.roles)
    user = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        nickname=payload.nickname,
        avatar="",
        roles=payload.roles,
        permissions=permissions,
        is_active=payload.is_active,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise UserConflictError("用户名已存在") from exc
    await session.refresh(user)
    return UserOut.model_validate(user)


async def update_user(
    session: AsyncSession,
    user_id: int,
    payload: UserUpdate,
    current_user: User,
) -> UserOut:
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("用户不存在")
    data = payload.model_dump(exclude_unset=True)
    if data.get("roles") is not None:
        await _validate_roles(session, data["roles"])
    if user_id == current_user.id and data.get("is_active") is False:
        raise UserConflictError("不能禁用当前登录账号")
    new_roles = data.get("roles", user.roles or [])
    new_active = data.get("is_active", user.is_active)
    was_active_admin = user.is_active and "admin" in (user.roles or [])
    will_be_active_admin = bool(new_active) and "admin" in (new_roles or [])
    if was_active_admin and not will_be_active_admin:
        if await _other_active_admins(session, user.id) == 0:
            raise UserConflictError("不能移除或禁用最后一个启用状态的管理员")
    if data.get("nickname") is not None:
        user.nickname = data["nickname"]
    if data.get("roles") is not None:
        user.roles = data["roles"]
        user.permissions = await role_permissions(session, data["roles"])
    if data.get("is_active") is not None:
        user.is_active = data["is_active"]
        if data["is_active"] is False:
            await _revoke_tokens(session, user.id)
    await session.commit()
    await session.refresh(user)
    return UserOut.model_validate(user)


async def reset_user_password(
    session: AsyncSession, user_id: int, password: str
) -> None:
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("用户不存在")
    user.password_hash = hash_password(password)
    await _revoke_tokens(session, user.id)
    await session.commit()


async def delete_user(
    session: AsyncSession, user_id: int, current_user: User
) -> None:
    user = await session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("用户不存在")
    if user_id == current_user.id:
        raise UserConflictError("不能删除当前登录账号")
    if user.is_active and "admin" in (user.roles or []):
        if await _other_active_admins(session, user.id) == 0:
            raise UserConflictError("不能删除最后一个启用状态的管理员")
    await _revoke_tokens(session, user.id)
    await session.delete(user)
    await session.commit()
