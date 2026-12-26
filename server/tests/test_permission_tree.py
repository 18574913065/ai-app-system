from httpx import AsyncClient

from app.core.permissions import ALL_PERMISSIONS
from tests.conftest import auth_headers, login


def _collect_codes(nodes: list[dict]) -> set[str]:
    codes: set[str] = set()
    for node in nodes:
        if node["code"]:
            codes.add(node["code"])
        if node["type"] == "button":
            assert node["children"] == []
        codes |= _collect_codes(node["children"])
    return codes


async def test_permission_tree_structure_and_access(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)

    response = await client.get(
        "/api/ai/system/permissions/tree", headers=headers
    )
    assert response.status_code == 200
    tree = response.json()["data"]
    assert tree and all(node["type"] == "directory" for node in tree)
    assert _collect_codes(tree) == set(ALL_PERMISSIONS)

    workorder = next(
        node
        for directory in tree
        for node in directory["children"]
        if node["name"] == "生产工单"
    )
    assert workorder["code"] == "mes:workorder:view"
    assert {child["code"] for child in workorder["children"]} == {
        "mes:workorder:create",
        "mes:workorder:edit",
        "mes:workorder:status",
        "mes:workorder:delete",
    }

    common = await login(client, "common")
    forbidden = await client.get(
        "/api/ai/system/permissions/tree", headers=auth_headers(common)
    )
    assert forbidden.status_code == 403


async def test_role_button_permission_implies_menu_access(client: AsyncClient):
    admin = await login(client, "admin")
    headers = auth_headers(admin)

    created = await client.post(
        "/api/ai/system/roles",
        headers=headers,
        json={
            "code": "qa_perm_implied",
            "name": "按钮联动测试",
            "permissions": ["mes:workorder:create"],
        },
    )
    assert created.status_code == 201, created.text
    role = created.json()["data"]
    assert role["permissions"] == [
        "mes:workorder:create",
        "mes:workorder:view",
    ]

    deleted = await client.delete(
        f"/api/ai/system/roles/{role['id']}", headers=headers
    )
    assert deleted.status_code == 200
