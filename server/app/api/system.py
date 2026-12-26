from fastapi import APIRouter, HTTPException, Query

from app.core.deps import (
    DbSession,
    RoleManager,
    RoleViewer,
    UserManager,
    UserViewer,
)
from app.schemas.system import (
    PermissionTreeResponse,
    RoleCreate,
    RoleDeleteResponse,
    RoleListResponse,
    RoleResponse,
    RoleUpdate,
    UserCreate,
    UserDeleteResponse,
    UserListResponse,
    UserPasswordReset,
    UserPasswordResetResponse,
    UserResponse,
    UserUpdate,
)
from app.services import system as system_service

router = APIRouter(prefix="/api/ai/system", tags=["系统管理"])


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(
        exc, (system_service.RoleNotFoundError, system_service.UserNotFoundError)
    ):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(
        exc, (system_service.RoleConflictError, system_service.UserConflictError)
    ):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


@router.get("/permissions/tree", response_model=PermissionTreeResponse)
async def permission_tree(_: RoleViewer, session: DbSession):
    return PermissionTreeResponse(
        data=await system_service.list_permission_tree(session)
    )


@router.get("/roles", response_model=RoleListResponse)
async def list_roles(
    _: RoleViewer,
    session: DbSession,
    keyword: str | None = Query(default=None, max_length=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
):
    roles, total = await system_service.list_roles(
        session, keyword=keyword, page=page, page_size=page_size
    )
    return RoleListResponse(data=roles, total=total)


@router.post("/roles", response_model=RoleResponse, status_code=201)
async def create_role(payload: RoleCreate, _: RoleManager, session: DbSession):
    try:
        role = await system_service.create_role(session, payload)
    except (system_service.RoleConflictError, system_service.RoleValidationError) as exc:
        raise _http_error(exc) from exc
    return RoleResponse(data=role)


@router.patch("/roles/{role_id}", response_model=RoleResponse)
async def update_role(
    role_id: int, payload: RoleUpdate, _: RoleManager, session: DbSession
):
    try:
        role = await system_service.update_role(session, role_id, payload)
    except (
        system_service.RoleNotFoundError,
        system_service.RoleConflictError,
        system_service.RoleValidationError,
    ) as exc:
        raise _http_error(exc) from exc
    return RoleResponse(data=role)


@router.delete("/roles/{role_id}", response_model=RoleDeleteResponse)
async def delete_role(role_id: int, _: RoleManager, session: DbSession):
    try:
        await system_service.delete_role(session, role_id)
    except (
        system_service.RoleNotFoundError,
        system_service.RoleConflictError,
    ) as exc:
        raise _http_error(exc) from exc
    return RoleDeleteResponse(data={"id": role_id})


@router.get("/users", response_model=UserListResponse)
async def list_users(
    _: UserViewer,
    session: DbSession,
    keyword: str | None = Query(default=None, max_length=100),
    role: str | None = Query(default=None, max_length=32),
    is_active: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
):
    users, total = await system_service.list_users(
        session,
        keyword=keyword,
        role=role,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )
    return UserListResponse(data=users, total=total)


@router.post("/users", response_model=UserResponse, status_code=201)
async def create_user(payload: UserCreate, _: UserManager, session: DbSession):
    try:
        user = await system_service.create_user(session, payload)
    except (system_service.UserConflictError, system_service.UserValidationError) as exc:
        raise _http_error(exc) from exc
    return UserResponse(data=user)


@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    payload: UserUpdate,
    current_user: UserManager,
    session: DbSession,
):
    try:
        user = await system_service.update_user(
            session, user_id, payload, current_user
        )
    except (
        system_service.UserNotFoundError,
        system_service.UserConflictError,
        system_service.UserValidationError,
    ) as exc:
        raise _http_error(exc) from exc
    return UserResponse(data=user)


@router.post(
    "/users/{user_id}/reset-password", response_model=UserPasswordResetResponse
)
async def reset_user_password(
    user_id: int, payload: UserPasswordReset, _: UserManager, session: DbSession
):
    try:
        await system_service.reset_user_password(session, user_id, payload.password)
    except system_service.UserNotFoundError as exc:
        raise _http_error(exc) from exc
    return UserPasswordResetResponse(data={"id": user_id})


@router.delete("/users/{user_id}", response_model=UserDeleteResponse)
async def delete_user(
    user_id: int, current_user: UserManager, session: DbSession
):
    try:
        await system_service.delete_user(session, user_id, current_user)
    except (
        system_service.UserNotFoundError,
        system_service.UserConflictError,
    ) as exc:
        raise _http_error(exc) from exc
    return UserDeleteResponse(data={"id": user_id})
