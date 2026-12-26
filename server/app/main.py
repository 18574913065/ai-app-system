from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import auth, conversations, knowledge, mes, runs, system
from app.core.config import get_settings
from app.db.seed import seed_permission_points, seed_roles, seed_users
from app.db.session import SessionLocal, engine
from app.models import (  # noqa: F401
    AuditLog,
    Conversation,
    KnowledgeChunk,
    KnowledgeDocument,
    Message,
    MesWorkOrder,
    PermissionPoint,
    RefreshToken,
    Role,
    Run,
    ToolCall,
    User,
)
from app.models.user import Base

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.db_auto_create:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    await seed_permission_points()
    await seed_roles()
    await seed_users()
    yield
    await engine.dispose()


app = FastAPI(
    title="wsAdmin AI API",
    version="0.1.0",
    docs_url="/docs" if settings.app_env != "production" else None,
    redoc_url=None,
    lifespan=lifespan,
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
app.include_router(auth.router)
app.include_router(conversations.router)
app.include_router(knowledge.router)
app.include_router(mes.router)
app.include_router(runs.router)
app.include_router(system.router)


@app.get("/health")
async def health():
    try:
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="数据库不可用") from exc
    return {"status": "ok"}
