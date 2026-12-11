from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User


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
                    permissions=["ai:chat:use", "ai:mes:read"],
                ),
            ]
        )
        await session.commit()
