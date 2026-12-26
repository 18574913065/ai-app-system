from datetime import datetime

from httpx import AsyncClient

from tests.conftest import auth_headers, login


async def test_seed_accounts_can_login_with_expected_permissions(client: AsyncClient):
    admin = await login(client, "admin")
    common = await login(client, "common")

    assert admin["roles"] == ["admin"]
    assert admin["permissions"] == ["*:*:*"]
    assert admin["dataScope"] == "all"
    assert common["roles"] == ["common"]
    assert common["dataScope"] == "own_or_assigned"
    assert common["permissions"] == [
        "ai:chat:use",
        "mes:equipment:view",
        "mes:report:create",
        "mes:report:view",
        "mes:workorder:view",
    ]
    datetime.strptime(admin["expires"], "%Y/%m/%d %H:%M:%S")


async def test_login_failure_does_not_reveal_account_existence(client: AsyncClient):
    missing = await client.post(
        "/login", json={"username": "missing", "password": "wrong"}
    )
    wrong = await client.post(
        "/login", json={"username": "admin", "password": "wrong"}
    )

    assert missing.status_code == wrong.status_code == 401
    assert missing.json() == wrong.json() == {
        "success": False,
        "message": "用户名或密码错误",
    }


async def test_refresh_rotates_token_and_preserves_access(client: AsyncClient):
    original = await login(client)
    refreshed = await client.post(
        "/refresh-token", json={"refreshToken": original["refreshToken"]}
    )

    assert refreshed.status_code == 200
    refreshed_data = refreshed.json()["data"]
    assert refreshed_data["refreshToken"] != original["refreshToken"]
    assert refreshed_data["accessToken"] != original["accessToken"]

    routes = await client.get(
        "/get-async-routes", headers=auth_headers(refreshed_data)
    )
    assert routes.status_code == 200
    assert routes.json() == {"success": True, "data": []}

    reused = await client.post(
        "/refresh-token", json={"refreshToken": original["refreshToken"]}
    )
    assert reused.status_code == 401


async def test_protected_routes_require_access_token(client: AsyncClient):
    response = await client.get("/get-async-routes")
    assert response.status_code == 401


async def test_health_checks_database(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
