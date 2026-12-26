from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import has_all_permissions, has_any_permission
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User
from app.services.system import effective_permissions

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="登录状态无效或已过期",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthorized
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise unauthorized
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise unauthorized from exc
    user = await session.get(User, user_id)
    if user is None:
        raise unauthorized
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号已禁用",
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.user_id = user.id
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_roles(*roles: str):
    async def checker(user: CurrentUser) -> User:
        if not set(user.roles or []).intersection(roles):
            raise HTTPException(status_code=403, detail="没有操作权限")
        return user

    return checker


AdminUser = Annotated[User, Depends(require_roles("admin"))]
DbSession = Annotated[AsyncSession, Depends(get_db)]


async def ensure_permissions(
    user: User, session: AsyncSession, *codes: str
) -> None:
    if "admin" in (user.roles or []):
        return
    permissions = await effective_permissions(session, user)
    if not has_all_permissions(permissions, codes):
        raise HTTPException(status_code=403, detail="没有操作权限")


def require_permissions(*codes: str):
    async def checker(user: CurrentUser, session: DbSession) -> User:
        await ensure_permissions(user, session, *codes)
        return user

    return checker


def require_any_permissions(*codes: str):
    async def checker(user: CurrentUser, session: DbSession) -> User:
        if "admin" in (user.roles or []):
            return user
        permissions = await effective_permissions(session, user)
        if not has_any_permission(permissions, codes):
            raise HTTPException(status_code=403, detail="没有操作权限")
        return user

    return checker


ChatUser = Annotated[User, Depends(require_permissions("ai:chat:use"))]
KnowledgeViewer = Annotated[
    User, Depends(require_permissions("ai:knowledge:view"))
]
KnowledgeManager = Annotated[
    User, Depends(require_permissions("ai:knowledge:manage"))
]
WorkOrderViewer = Annotated[
    User, Depends(require_permissions("mes:workorder:view"))
]
WorkOrderCreator = Annotated[
    User, Depends(require_permissions("mes:workorder:create"))
]
WorkOrderDeleter = Annotated[
    User, Depends(require_permissions("mes:workorder:delete"))
]
WorkOrderFormUser = Annotated[
    User,
    Depends(require_any_permissions("mes:workorder:create", "mes:workorder:edit")),
]
EquipmentViewer = Annotated[
    User, Depends(require_permissions("mes:equipment:view"))
]
EquipmentCreator = Annotated[
    User, Depends(require_permissions("mes:equipment:create"))
]
EquipmentEditor = Annotated[
    User, Depends(require_permissions("mes:equipment:edit"))
]
EquipmentDeleter = Annotated[
    User, Depends(require_permissions("mes:equipment:delete"))
]
ReportViewer = Annotated[
    User, Depends(require_permissions("mes:report:view"))
]
ReportCreator = Annotated[
    User, Depends(require_permissions("mes:report:create"))
]
RoleViewer = Annotated[
    User, Depends(require_permissions("system:role:view"))
]
RoleManager = Annotated[
    User, Depends(require_permissions("system:role:manage"))
]
UserViewer = Annotated[
    User, Depends(require_permissions("system:user:view"))
]
UserManager = Annotated[
    User, Depends(require_permissions("system:user:manage"))
]
