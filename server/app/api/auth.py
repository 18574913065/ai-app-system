from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import CurrentUser, DbSession
from app.core.rate_limit import login_rate_limiter
from app.core.security import (
    create_access_token,
    format_expires,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    utc_now,
    verify_password,
)
from app.models.user import RefreshToken, User
from app.schemas.auth import (
    AsyncRoutesResponse,
    LoginData,
    LoginRequest,
    LoginResponse,
    RefreshRequest,
    RefreshResponse,
    TokenData,
)
from app.services.system import effective_data_scope, effective_permissions

router = APIRouter()
dummy_password_hash = hash_password("not-a-real-user-password")


def auth_error(message: str) -> JSONResponse:
    return JSONResponse(status_code=401, content={"success": False, "message": message})


async def create_refresh_token(
    session: AsyncSession, user_id: int
) -> tuple[str, datetime]:
    settings = get_settings()
    token = generate_refresh_token()
    expires_at = utc_now() + timedelta(days=settings.refresh_token_days)
    session.add(
        RefreshToken(
            user_id=user_id,
            token_hash=hash_refresh_token(token),
            expires_at=expires_at,
        )
    )
    return token, expires_at


async def issue_token_data(session: AsyncSession, user_id: int) -> TokenData:
    access_token, access_expires_at = create_access_token(user_id)
    refresh_token, _ = await create_refresh_token(session, user_id)
    return TokenData(
        accessToken=access_token,
        refreshToken=refresh_token,
        expires=format_expires(access_expires_at),
    )


@router.post("/login", response_model=LoginResponse)
async def login(
    payload: LoginRequest,
    session: DbSession,
    _: None = Depends(login_rate_limiter),
):
    result = await session.execute(
        select(User).where(User.username == payload.username)
    )
    user = result.scalar_one_or_none()
    password_hash = user.password_hash if user else dummy_password_hash
    password_correct = verify_password(payload.password, password_hash)
    if user is None or not password_correct:
        return auth_error("用户名或密码错误")
    if not user.is_active:
        return auth_error("账号已禁用")

    permissions = await effective_permissions(session, user)
    data_scope = await effective_data_scope(session, user)
    tokens = await issue_token_data(session, user.id)
    await session.commit()
    return LoginResponse(
        data=LoginData(
            id=user.id,
            avatar=user.avatar,
            username=user.username,
            nickname=user.nickname,
            roles=user.roles,
            permissions=permissions,
            dataScope=data_scope,
            **tokens.model_dump(),
        )
    )


@router.post("/refresh-token", response_model=RefreshResponse)
async def refresh_token(payload: RefreshRequest, session: DbSession):
    result = await session.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(payload.refreshToken))
        .with_for_update()
    )
    stored_token = result.scalar_one_or_none()
    if stored_token is None or stored_token.revoked_at is not None:
        return auth_error("refresh token 无效或已过期")

    expires_at = stored_token.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=utc_now().tzinfo)
    if expires_at <= utc_now():
        stored_token.revoked_at = utc_now()
        await session.commit()
        return auth_error("refresh token 无效或已过期")

    user = await session.get(User, stored_token.user_id)
    if user is None:
        return auth_error("refresh token 无效或已过期")
    if not user.is_active:
        return auth_error("账号已禁用")

    stored_token.revoked_at = utc_now()
    tokens = await issue_token_data(session, user.id)
    await session.commit()
    return RefreshResponse(data=tokens)


@router.get("/get-async-routes", response_model=AsyncRoutesResponse)
async def get_async_routes(_: CurrentUser):
    return AsyncRoutesResponse()
