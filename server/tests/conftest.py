import os
from collections.abc import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["DB_AUTO_CREATE"] = "true"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-p0-tests"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["COMMON_PASSWORD"] = "test-common-password"
os.environ["SSE_ECHO_INTERVAL_MS"] = "5"
os.environ["SSE_HEARTBEAT_SECONDS"] = "0.02"

from app.core.rate_limit import ai_rate_limiter, login_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def reset_rate_limiters() -> AsyncIterator[None]:
    login_rate_limiter._hits.clear()
    ai_rate_limiter._hits.clear()
    yield
    login_rate_limiter._hits.clear()
    ai_rate_limiter._hits.clear()


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as test_client:
            yield test_client


async def login(client: AsyncClient, username: str = "admin") -> dict:
    password = (
        "test-admin-password" if username == "admin" else "test-common-password"
    )
    response = await client.post(
        "/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    return response.json()["data"]


def auth_headers(token_data: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_data['accessToken']}"}
