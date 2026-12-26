from httpx import AsyncClient

from tests.conftest import auth_headers, login


async def test_role_crud_and_builtin_protection(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)

    created = await client.post(
        "/api/ai/system/roles",
        headers=headers,
        json={
            "code": "qa_role_a",
            "name": "测试角色A",
            "description": "角色测试",
            "permissions": ["ai:chat:use", "ai:chat:use"],
            "enabled": True,
        },
    )
    assert created.status_code == 201
    role = created.json()["data"]
    assert role["code"] == "qa_role_a"
    assert role["permissions"] == ["ai:chat:use"]
    assert role["user_count"] == 0

    duplicate = await client.post(
        "/api/ai/system/roles",
        headers=headers,
        json={"code": "qa_role_a", "name": "重复角色"},
    )
    assert duplicate.status_code == 409

    updated = await client.patch(
        f"/api/ai/system/roles/{role['id']}",
        headers=headers,
        json={
            "name": "测试角色A改",
            "permissions": ["mes:workorder:view"],
            "data_scope": "all",
            "enabled": False,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["name"] == "测试角色A改"
    assert updated.json()["data"]["permissions"] == ["mes:workorder:view"]
    assert updated.json()["data"]["data_scope"] == "all"
    assert updated.json()["data"]["enabled"] is False

    listed = await client.get(
        "/api/ai/system/roles",
        headers=headers,
        params={"keyword": "qa_role_a", "page": 1, "page_size": 10},
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    deleted = await client.delete(
        f"/api/ai/system/roles/{role['id']}", headers=headers
    )
    assert deleted.status_code == 200
    assert deleted.json()["data"]["id"] == role["id"]

    all_roles = await client.get(
        "/api/ai/system/roles", headers=headers, params={"page_size": 100}
    )
    admin_role = next(
        item for item in all_roles.json()["data"] if item["code"] == "admin"
    )
    disable_admin = await client.patch(
        f"/api/ai/system/roles/{admin_role['id']}",
        headers=headers,
        json={"enabled": False},
    )
    assert disable_admin.status_code == 409
    delete_admin = await client.delete(
        f"/api/ai/system/roles/{admin_role['id']}", headers=headers
    )
    assert delete_admin.status_code == 409


async def test_role_assigned_cannot_be_deleted(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)
    role = (
        await client.post(
            "/api/ai/system/roles",
            headers=headers,
            json={"code": "qa_role_used", "name": "已使用角色"},
        )
    ).json()["data"]
    user = (
        await client.post(
            "/api/ai/system/users",
            headers=headers,
            json={
                "username": "qa_user_used",
                "nickname": "角色占用用户",
                "password": "Passw0rd!23",
                "roles": ["qa_role_used"],
            },
        )
    ).json()["data"]

    blocked = await client.delete(
        f"/api/ai/system/roles/{role['id']}", headers=headers
    )
    assert blocked.status_code == 409
    await client.delete(f"/api/ai/system/users/{user['id']}", headers=headers)
    deleted = await client.delete(
        f"/api/ai/system/roles/{role['id']}", headers=headers
    )
    assert deleted.status_code == 200


async def test_user_management_lifecycle(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)

    created = await client.post(
        "/api/ai/system/users",
        headers=headers,
        json={
            "username": "qa_user_a",
            "nickname": "测试用户A",
            "password": "Passw0rd!23",
            "roles": ["common"],
            "is_active": True,
        },
    )
    assert created.status_code == 201
    user = created.json()["data"]
    assert user["permissions"] == [
        "ai:chat:use",
        "mes:equipment:view",
        "mes:report:create",
        "mes:report:view",
        "mes:workorder:view",
    ]
    assert user["is_active"] is True

    duplicate = await client.post(
        "/api/ai/system/users",
        headers=headers,
        json={
            "username": "qa_user_a",
            "nickname": "重复用户",
            "password": "Passw0rd!23",
            "roles": ["common"],
        },
    )
    assert duplicate.status_code == 409

    bad_role = await client.post(
        "/api/ai/system/users",
        headers=headers,
        json={
            "username": "qa_user_bad_role",
            "nickname": "坏角色用户",
            "password": "Passw0rd!23",
            "roles": ["missing-role"],
        },
    )
    assert bad_role.status_code == 400

    filtered = await client.get(
        "/api/ai/system/users",
        headers=headers,
        params={"keyword": "qa_user_a", "role": "common", "is_active": True},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    login_response = await client.post(
        "/login", json={"username": "qa_user_a", "password": "Passw0rd!23"}
    )
    assert login_response.status_code == 200
    user_login = login_response.json()["data"]
    assert user_login["roles"] == ["common"]
    assert user_login["id"] == user["id"]
    assert user_login["dataScope"] == "own_or_assigned"

    old_refresh = user_login["refreshToken"]
    reset = await client.post(
        f"/api/ai/system/users/{user['id']}/reset-password",
        headers=headers,
        json={"password": "NewPassw0rd!23"},
    )
    assert reset.status_code == 200
    old_refresh_result = await client.post(
        "/refresh-token", json={"refreshToken": old_refresh}
    )
    assert old_refresh_result.status_code == 401
    old_password_login = await client.post(
        "/login", json={"username": "qa_user_a", "password": "Passw0rd!23"}
    )
    assert old_password_login.status_code == 401
    new_login = await client.post(
        "/login", json={"username": "qa_user_a", "password": "NewPassw0rd!23"}
    )
    assert new_login.status_code == 200

    new_tokens = new_login.json()["data"]
    disabled = await client.patch(
        f"/api/ai/system/users/{user['id']}",
        headers=headers,
        json={"nickname": "测试用户A改", "is_active": False},
    )
    assert disabled.status_code == 200
    assert disabled.json()["data"]["is_active"] is False
    disabled_access = await client.get(
        "/get-async-routes", headers=auth_headers(new_tokens)
    )
    assert disabled_access.status_code == 401
    disabled_login = await client.post(
        "/login", json={"username": "qa_user_a", "password": "NewPassw0rd!23"}
    )
    assert disabled_login.status_code == 401

    enabled = await client.patch(
        f"/api/ai/system/users/{user['id']}",
        headers=headers,
        json={"is_active": True},
    )
    assert enabled.status_code == 200
    assert enabled.json()["data"]["is_active"] is True

    deleted = await client.delete(
        f"/api/ai/system/users/{user['id']}", headers=headers
    )
    assert deleted.status_code == 200
    missing = await client.delete(
        f"/api/ai/system/users/{user['id']}", headers=headers
    )
    assert missing.status_code == 404


async def test_admin_self_and_last_admin_protection(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)
    users = await client.get(
        "/api/ai/system/users",
        headers=headers,
        params={"keyword": "admin"},
    )
    admin_user = next(
        item for item in users.json()["data"] if item["username"] == "admin"
    )

    self_disable = await client.patch(
        f"/api/ai/system/users/{admin_user['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert self_disable.status_code == 409
    self_delete = await client.delete(
        f"/api/ai/system/users/{admin_user['id']}", headers=headers
    )
    assert self_delete.status_code == 409
    demote_last_admin = await client.patch(
        f"/api/ai/system/users/{admin_user['id']}",
        headers=headers,
        json={"roles": ["common"]},
    )
    assert demote_last_admin.status_code == 409


async def test_common_user_cannot_access_system_api(client: AsyncClient):
    common = await login(client, "common")
    headers = auth_headers(common)
    assert (
        await client.get("/api/ai/system/roles", headers=headers)
    ).status_code == 403
    assert (
        await client.get("/api/ai/system/users", headers=headers)
    ).status_code == 403


async def test_knowledge_permission_grants_knowledge_api(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)
    role = (
        await client.post(
            "/api/ai/system/roles",
            headers=headers,
            json={
                "code": "qa_knowledge_role",
                "name": "知识库角色",
                "permissions": ["ai:knowledge:manage"],
            },
        )
    ).json()["data"]
    user = (
        await client.post(
            "/api/ai/system/users",
            headers=headers,
            json={
                "username": "qa_knowledge_user",
                "nickname": "知识库用户",
                "password": "Passw0rd!23",
                "roles": ["qa_knowledge_role"],
            },
        )
    ).json()["data"]

    login_response = await client.post(
        "/login", json={"username": "qa_knowledge_user", "password": "Passw0rd!23"}
    )
    assert login_response.status_code == 200
    user_tokens = login_response.json()["data"]
    assert "ai:knowledge:manage" in user_tokens["permissions"]
    allowed = await client.get(
        "/api/ai/knowledge/documents", headers=auth_headers(user_tokens)
    )
    assert allowed.status_code == 200

    common = await login(client, "common")
    forbidden = await client.get(
        "/api/ai/knowledge/documents", headers=auth_headers(common)
    )
    assert forbidden.status_code == 403

    await client.delete(f"/api/ai/system/users/{user['id']}", headers=headers)
    await client.delete(f"/api/ai/system/roles/{role['id']}", headers=headers)
