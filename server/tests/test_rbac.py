from httpx import AsyncClient

from app.agent import tools
from tests.conftest import auth_headers, login


async def create_role(
    client: AsyncClient,
    headers: dict[str, str],
    code: str,
    permissions: list[str],
    *,
    data_scope: str = "own_or_assigned",
):
    return await client.post(
        "/api/ai/system/roles",
        headers=headers,
        json={
            "code": code,
            "name": f"测试角色-{code}",
            "permissions": permissions,
            "data_scope": data_scope,
        },
    )


async def create_user(
    client: AsyncClient,
    headers: dict[str, str],
    username: str,
    roles: list[str],
):
    response = await client.post(
        "/api/ai/system/users",
        headers=headers,
        json={
            "username": username,
            "nickname": f"测试用户-{username}",
            "password": "Passw0rd!23",
            "roles": roles,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def login_user(client: AsyncClient, username: str) -> dict:
    response = await client.post(
        "/login", json={"username": username, "password": "Passw0rd!23"}
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def create_order(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    code: str = "RBAC-P1",
    quantity: float = 10,
    assignee_id: int | None = None,
):
    response = await client.post(
        "/api/ai/mes/work-orders",
        headers=headers,
        json={
            "product_code": code,
            "product_name": f"权限测试产品-{code}",
            "quantity": quantity,
            "unit": "件",
            "production_line": "RBAC线",
            "assignee_id": assignee_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


async def test_permission_normalization_and_admin_protection(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)

    legacy = await create_role(
        client,
        headers,
        "qa_rbac_legacy",
        ["mes:workorder:manage", "ai:mes:read", "ai:knowledge:manage"],
    )
    assert legacy.status_code == 201, legacy.text
    role = legacy.json()["data"]
    assert role["data_scope"] == "own_or_assigned"
    permissions = set(role["permissions"])
    assert {
        "mes:workorder:view",
        "mes:workorder:create",
        "mes:workorder:edit",
        "mes:workorder:status",
        "mes:workorder:delete",
        "mes:equipment:view",
        "mes:report:view",
        "ai:knowledge:view",
        "ai:knowledge:manage",
    }.issubset(permissions)
    assert "ai:mes:read" not in permissions
    assert "mes:workorder:manage" not in permissions

    unknown = await create_role(client, headers, "qa_rbac_unknown", ["unknown:code:x"])
    assert unknown.status_code == 400

    wildcard = await create_role(client, headers, "qa_rbac_wild", ["*:*:*"])
    assert wildcard.status_code == 400

    roles = await client.get(
        "/api/ai/system/roles", headers=headers, params={"page_size": 100}
    )
    admin_role = next(
        item for item in roles.json()["data"] if item["code"] == "admin"
    )
    protect_permissions = await client.patch(
        f"/api/ai/system/roles/{admin_role['id']}",
        headers=headers,
        json={"permissions": ["ai:chat:use"]},
    )
    assert protect_permissions.status_code == 409
    protect_scope = await client.patch(
        f"/api/ai/system/roles/{admin_role['id']}",
        headers=headers,
        json={"data_scope": "own_or_assigned"},
    )
    assert protect_scope.status_code == 409

    await client.delete(
        f"/api/ai/system/roles/{role['id']}", headers=headers
    )


async def test_role_matrix_and_data_scope(client: AsyncClient):
    admin = await login(client, "admin")
    admin_headers = auth_headers(admin)
    viewer_role = (
        await create_role(
            client,
            admin_headers,
            "qa_rbac_viewer",
            ["mes:workorder:view", "mes:equipment:view", "mes:report:view"],
            data_scope="all",
        )
    ).json()["data"]
    operator_role = (
        await create_role(
            client,
            admin_headers,
            "qa_rbac_operator",
            [
                "ai:chat:use",
                "mes:workorder:view",
                "mes:equipment:view",
                "mes:report:view",
                "mes:report:create",
            ],
            data_scope="own_or_assigned",
        )
    ).json()["data"]
    manager_role = (
        await create_role(
            client,
            admin_headers,
            "qa_rbac_manager",
            [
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
            data_scope="all",
        )
    ).json()["data"]
    empty_role = (
        await create_role(client, admin_headers, "qa_rbac_empty", [])
    ).json()["data"]

    viewer = await create_user(
        client, admin_headers, "qa_rbac_viewer1", ["qa_rbac_viewer"]
    )
    operator = await create_user(
        client, admin_headers, "qa_rbac_operator1", ["qa_rbac_operator"]
    )
    await create_user(
        client, admin_headers, "qa_rbac_manager1", ["qa_rbac_manager"]
    )
    await create_user(client, admin_headers, "qa_rbac_empty1", ["qa_rbac_empty"])

    viewer_tokens = await login_user(client, "qa_rbac_viewer1")
    operator_tokens = await login_user(client, "qa_rbac_operator1")
    manager_tokens = await login_user(client, "qa_rbac_manager1")
    empty_tokens = await login_user(client, "qa_rbac_empty1")
    assert viewer_tokens["dataScope"] == "all"
    assert operator_tokens["dataScope"] == "own_or_assigned"
    assert manager_tokens["dataScope"] == "all"
    assert empty_tokens["permissions"] == []

    own_order = await create_order(
        client, admin_headers, code="RBAC-OWN", assignee_id=operator["id"]
    )
    manager_created = await create_order(
        client, admin_headers, code="RBAC-OTHER"
    )
    for order in (own_order, manager_created):
        url = f"/api/ai/mes/work-orders/{order['id']}"
        await client.patch(
            url, headers=admin_headers, json={"status": "released"}
        )
        await client.patch(
            url, headers=admin_headers, json={"status": "in_progress"}
        )

    # 只读访客：可读不可写
    viewer_headers = auth_headers(viewer_tokens)
    listed = await client.get(
        "/api/ai/mes/work-orders?keyword=RBAC&page_size=50",
        headers=viewer_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert (
        await client.get("/api/ai/mes/equipments", headers=viewer_headers)
    ).status_code == 200
    assert (
        await client.post(
            "/api/ai/mes/equipments",
            headers=viewer_headers,
            json={"name": "设备", "model": "M", "status": "idle"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/ai/mes/work-orders/{own_order['id']}/logs",
            headers=viewer_headers,
            json={"quantity": 1},
        )
    ).status_code == 403
    assert (
        await client.get("/api/ai/conversations", headers=viewer_headers)
    ).status_code == 403
    assert (
        await client.delete(
            f"/api/ai/mes/work-orders/{manager_created['id']}",
            headers=viewer_headers,
        )
    ).status_code == 403

    # 生产主管：可建单/改单/流转/设备新增编辑，不可删除
    manager_headers = auth_headers(manager_tokens)
    manager_order = await client.post(
        "/api/ai/mes/work-orders",
        headers=manager_headers,
        json={
            "product_code": "RBAC-MGR",
            "product_name": "主管建单",
            "quantity": 5,
            "unit": "件",
        },
    )
    assert manager_order.status_code == 201, manager_order.text
    manager_order_id = manager_order.json()["data"]["id"]
    assert (
        await client.patch(
            f"/api/ai/mes/work-orders/{manager_order_id}",
            headers=manager_headers,
            json={"status": "released"},
        )
    ).status_code == 200
    assert (
        await client.patch(
            f"/api/ai/mes/work-orders/{manager_order_id}",
            headers=manager_headers,
            json={"priority": "high"},
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/ai/mes/work-orders/{manager_order_id}",
            headers=manager_headers,
        )
    ).status_code == 403
    created_eq = await client.post(
        "/api/ai/mes/equipments",
        headers=manager_headers,
        json={"name": "主管设备", "model": "M-1", "status": "idle"},
    )
    assert created_eq.status_code == 201, created_eq.text
    eq_id = created_eq.json()["data"]["id"]
    assert (
        await client.patch(
            f"/api/ai/mes/equipments/{eq_id}",
            headers=manager_headers,
            json={"name": "主管设备改"},
        )
    ).status_code == 200
    assert (
        await client.delete(
            f"/api/ai/mes/equipments/{eq_id}", headers=manager_headers
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/ai/mes/work-orders/{own_order['id']}/logs",
            headers=manager_headers,
            json={"quantity": 1},
        )
    ).status_code == 201

    # 操作工：仅本人/被指派数据，可报工，不可建单改单
    operator_headers = auth_headers(operator_tokens)
    operator_list = await client.get(
        "/api/ai/mes/work-orders?keyword=RBAC&page_size=50",
        headers=operator_headers,
    )
    assert operator_list.status_code == 200
    assert operator_list.json()["total"] == 1
    assert (
        await client.get(
            f"/api/ai/mes/work-orders/{manager_created['id']}",
            headers=operator_headers,
        )
    ).status_code == 404
    assert (
        await client.post(
            "/api/ai/mes/work-orders",
            headers=operator_headers,
            json={
                "product_code": "RBAC-DENY",
                "product_name": "无权建单",
                "quantity": 1,
                "unit": "件",
            },
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/ai/mes/work-orders/{own_order['id']}",
            headers=operator_headers,
            json={"priority": "high"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/ai/mes/work-orders/{own_order['id']}/logs",
            headers=operator_headers,
            json={"quantity": 1},
        )
    ).status_code == 201
    assert (
        await client.post(
            f"/api/ai/mes/work-orders/{manager_created['id']}/logs",
            headers=operator_headers,
            json={"quantity": 1},
        )
    ).status_code == 404

    # 数据范围与看板：无权限用户统计为零，操作工只统计自己的工单
    empty_dashboard = await client.get(
        "/api/ai/mes/dashboard", headers=auth_headers(empty_tokens)
    )
    assert empty_dashboard.status_code == 200
    assert empty_dashboard.json()["data"]["work_order_total"] == 0
    assert empty_dashboard.json()["data"]["equipment_total"] == 0
    assert (
        await client.get(
            "/api/ai/mes/work-orders", headers=auth_headers(empty_tokens)
        )
    ).status_code == 403
    operator_dashboard = await client.get(
        "/api/ai/mes/dashboard", headers=operator_headers
    )
    assert operator_dashboard.status_code == 200
    assert operator_dashboard.json()["data"]["work_order_total"] == 1

    # 清理角色用户
    for user in (viewer, operator):
        await client.delete(
            f"/api/ai/system/users/{user['id']}", headers=admin_headers
        )
    for username in ("qa_rbac_manager1", "qa_rbac_empty1"):
        found = await client.get(
            "/api/ai/system/users",
            headers=admin_headers,
            params={"keyword": username},
        )
        for item in found.json()["data"]:
            await client.delete(
                f"/api/ai/system/users/{item['id']}", headers=admin_headers
            )
    for role in (viewer_role, operator_role, manager_role, empty_role):
        await client.delete(
            f"/api/ai/system/roles/{role['id']}", headers=admin_headers
        )


async def test_workorder_update_requires_split_permissions(client: AsyncClient):
    admin = await login(client, "admin")
    admin_headers = auth_headers(admin)
    editor_role = (
        await create_role(
            client,
            admin_headers,
            "qa_rbac_editor",
            ["mes:workorder:view", "mes:workorder:edit"],
            data_scope="all",
        )
    ).json()["data"]
    await create_role(
        client,
        admin_headers,
        "qa_rbac_status_only",
        ["mes:workorder:view", "mes:workorder:status"],
        data_scope="all",
    )
    editor = await create_user(
        client, admin_headers, "qa_rbac_editor1", ["qa_rbac_editor"]
    )
    status_user = await create_user(
        client, admin_headers, "qa_rbac_status1", ["qa_rbac_status_only"]
    )
    editor_tokens = await login_user(client, "qa_rbac_editor1")
    status_tokens = await login_user(client, "qa_rbac_status1")
    order = await create_order(client, admin_headers, code="RBAC-SPLIT")
    url = f"/api/ai/mes/work-orders/{order['id']}"

    assert (
        await client.patch(
            url, headers=auth_headers(editor_tokens), json={"priority": "high"}
        )
    ).status_code == 200
    assert (
        await client.patch(
            url,
            headers=auth_headers(editor_tokens),
            json={"status": "released"},
        )
    ).status_code == 403
    assert (
        await client.patch(
            url,
            headers=auth_headers(status_tokens),
            json={"status": "released"},
        )
    ).status_code == 200
    assert (
        await client.patch(
            url, headers=auth_headers(status_tokens), json={"priority": "high"}
        )
    ).status_code == 403
    assert (
        await client.patch(
            url,
            headers=auth_headers(status_tokens),
            json={"status": "in_progress", "priority": "high"},
        )
    ).status_code == 403

    for user in (editor, status_user):
        await client.delete(
            f"/api/ai/system/users/{user['id']}", headers=admin_headers
        )


async def test_ai_knowledge_and_system_permission_granularity(client: AsyncClient):
    admin = await login(client, "admin")
    admin_headers = auth_headers(admin)
    knowledge_view_role = (
        await create_role(
            client, admin_headers, "qa_rbac_kview", ["ai:knowledge:view"]
        )
    ).json()["data"]
    system_view_role = (
        await create_role(
            client, admin_headers, "qa_rbac_sysview", ["system:role:view"]
        )
    ).json()["data"]
    knowledge_user = await create_user(
        client, admin_headers, "qa_rbac_kview1", ["qa_rbac_kview"]
    )
    system_user = await create_user(
        client, admin_headers, "qa_rbac_sysview1", ["qa_rbac_sysview"]
    )

    k_tokens = await login_user(client, "qa_rbac_kview1")
    k_headers = auth_headers(k_tokens)
    assert (
        await client.get("/api/ai/conversations", headers=k_headers)
    ).status_code == 403
    assert (
        await client.get("/api/ai/knowledge/documents", headers=k_headers)
    ).status_code == 200
    assert (
        await client.delete(
            "/api/ai/knowledge/documents/999999", headers=k_headers
        )
    ).status_code == 403

    s_tokens = await login_user(client, "qa_rbac_sysview1")
    s_headers = auth_headers(s_tokens)
    assert (
        await client.get("/api/ai/system/roles", headers=s_headers)
    ).status_code == 200
    assert (
        await client.post(
            "/api/ai/system/roles",
            headers=s_headers,
            json={"code": "qa_rbac_denied", "name": "无权创建"},
        )
    ).status_code == 403
    assert (
        await client.get("/api/ai/system/users", headers=s_headers)
    ).status_code == 403

    for user in (knowledge_user, system_user):
        await client.delete(
            f"/api/ai/system/users/{user['id']}", headers=admin_headers
        )
    for role in (knowledge_view_role, system_view_role):
        await client.delete(
            f"/api/ai/system/roles/{role['id']}", headers=admin_headers
        )


def test_tool_update_dynamic_permissions():
    spec = tools.TOOL_REGISTRY["mes_work_order_update"]
    assert tools.required_permissions(spec, {"work_order_no": "WO-1"}) == (
        "mes:workorder:edit",
    )
    assert tools.required_permissions(
        spec, {"work_order_no": "WO-1", "status": "released"}
    ) == ("mes:workorder:status",)
    assert set(
        tools.required_permissions(
            spec,
            {"work_order_no": "WO-1", "status": "released", "priority": "high"},
        )
    ) == {"mes:workorder:edit", "mes:workorder:status"}
