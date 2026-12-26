from datetime import datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.user import User
from tests.conftest import auth_headers, login


async def user_id_by_name(username: str) -> int:
    async with SessionLocal() as session:
        result = await session.execute(
            select(User.id).where(User.username == username)
        )
        return result.scalar_one()


async def create_order(
    client: AsyncClient, tokens: dict, **overrides
) -> dict:
    payload = {
        "product_code": "P-100",
        "product_name": "测试产品",
        "quantity": 10,
        "unit": "件",
        "priority": "normal",
        "production_line": "一号线",
    }
    payload.update(overrides)
    response = await client.post(
        "/api/ai/mes/work-orders",
        headers=auth_headers(tokens),
        json=payload,
    )
    return response


async def test_admin_can_create_and_query_work_order(client: AsyncClient):
    tokens = await login(client)
    response = await create_order(client, tokens)
    assert response.status_code == 201
    order = response.json()["data"]
    assert order["status"] == "draft"
    assert order["work_order_no"].startswith("WO-")

    listed = await client.get(
        "/api/ai/mes/work-orders", headers=auth_headers(tokens)
    )
    assert listed.status_code == 200
    data = listed.json()
    assert data["total"] == 1
    assert data["data"][0]["work_order_no"] == order["work_order_no"]


async def test_common_user_cannot_create(client: AsyncClient):
    tokens = await login(client, "common")
    response = await create_order(client, tokens)
    assert response.status_code == 403


async def test_common_user_only_sees_owned_or_assigned(client: AsyncClient):
    admin = await login(client, "admin")
    common = await login(client, "common")
    order = (await create_order(client, admin)).json()["data"]

    visible = await client.get(
        "/api/ai/mes/work-orders", headers=auth_headers(common)
    )
    assert visible.json()["total"] == 0
    detail = await client.get(
        f"/api/ai/mes/work-orders/{order['id']}",
        headers=auth_headers(common),
    )
    assert detail.status_code == 404

    common_id = await user_id_by_name("common")
    assigned = await client.patch(
        f"/api/ai/mes/work-orders/{order['id']}",
        headers=auth_headers(admin),
        json={"assignee_id": common_id},
    )
    assert assigned.status_code == 200
    visible = await client.get(
        "/api/ai/mes/work-orders", headers=auth_headers(common)
    )
    assert visible.json()["total"] == 1


async def test_status_transitions_and_invalid_jump(client: AsyncClient):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]
    url = f"/api/ai/mes/work-orders/{order['id']}"

    invalid = await client.patch(
        url, headers=auth_headers(tokens), json={"status": "completed"}
    )
    assert invalid.status_code == 409

    for status in ["released", "in_progress"]:
        response = await client.patch(
            url, headers=auth_headers(tokens), json={"status": status}
        )
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == status

    # 未报工完工会被拦住，必须显式确认差异
    short = await client.patch(
        url, headers=auth_headers(tokens), json={"status": "completed"}
    )
    assert short.status_code == 409

    response = await client.patch(
        url,
        headers=auth_headers(tokens),
        json={"status": "completed", "confirm_short": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "completed"

    response = await client.patch(
        url, headers=auth_headers(tokens), json={"status": "closed"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "closed"

    closed = response.json()["data"]
    assert closed["actual_start"] is not None
    assert closed["actual_end"] is not None
    assert closed["closed_at"] is not None

    update_closed = await client.patch(
        url, headers=auth_headers(tokens), json={"remark": "改备注"}
    )
    assert update_closed.status_code == 400


async def test_common_user_cannot_update(client: AsyncClient):
    admin = await login(client, "admin")
    common = await login(client, "common")
    order = (await create_order(client, admin)).json()["data"]
    response = await client.patch(
        f"/api/ai/mes/work-orders/{order['id']}",
        headers=auth_headers(common),
        json={"priority": "high"},
    )
    assert response.status_code == 403


async def test_duplicate_create_is_rejected(client: AsyncClient):
    tokens = await login(client)
    start = (datetime.now() + timedelta(days=1)).replace(microsecond=0)
    planned = start.isoformat()
    first = await create_order(client, tokens, planned_start=planned)
    assert first.status_code == 201
    second = await create_order(client, tokens, planned_start=planned)
    assert second.status_code == 409


async def test_history_records_operations(client: AsyncClient):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]
    await client.patch(
        f"/api/ai/mes/work-orders/{order['id']}",
        headers=auth_headers(tokens),
        json={"status": "released"},
    )
    history = await client.get(
        f"/api/ai/mes/work-orders/{order['id']}/history",
        headers=auth_headers(tokens),
    )
    assert history.status_code == 200
    actions = [item["action"] for item in history.json()["data"]]
    assert "work_order.create" in actions
    assert "work_order.status" in actions


async def test_invalid_quantity_rejected(client: AsyncClient):
    tokens = await login(client)
    response = await create_order(client, tokens, quantity=0)
    assert response.status_code == 422


async def test_admin_can_create_and_query_equipment(client: AsyncClient):
    tokens = await login(client)
    payload = {
        "name": "数控车床1号",
        "model": "CNC-2000",
        "production_line": "一号线",
        "status": "idle",
        "remark": "生产设备",
    }
    response = await client.post(
        "/api/ai/mes/equipments",
        headers=auth_headers(tokens),
        json=payload,
    )
    assert response.status_code == 201
    equipment = response.json()["data"]
    assert equipment["name"] == "数控车床1号"
    assert equipment["equipment_no"].startswith("EQ-")
    assert equipment["status"] == "idle"

    listed = await client.get(
        "/api/ai/mes/equipments", headers=auth_headers(tokens)
    )
    assert listed.status_code == 200
    data = listed.json()
    assert data["total"] == 1
    assert data["data"][0]["equipment_no"] == equipment["equipment_no"]


async def test_common_user_cannot_create_equipment(client: AsyncClient):
    tokens = await login(client, "common")
    payload = {
        "name": "设备",
        "model": "M-100",
        "production_line": "一号线",
        "status": "idle",
    }
    response = await client.post(
        "/api/ai/mes/equipments",
        headers=auth_headers(tokens),
        json=payload,
    )
    assert response.status_code == 403


async def test_equipment_filtering_by_production_line(client: AsyncClient):
    tokens = await login(client)
    for i, line in enumerate(["一号线", "二号线", "三号线"]):
        await client.post(
            "/api/ai/mes/equipments",
            headers=auth_headers(tokens),
            json={
                "name": f"设备{i}",
                "model": f"M-{i}",
                "production_line": line,
                "status": "idle",
            },
        )

    filtered = await client.get(
        "/api/ai/mes/equipments?production_line=一号线",
        headers=auth_headers(tokens),
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["data"][0]["production_line"] == "一号线"


async def test_equipment_status_update(client: AsyncClient):
    tokens = await login(client)
    equipment = (
        await client.post(
            "/api/ai/mes/equipments",
            headers=auth_headers(tokens),
            json={
                "name": "设备",
                "model": "M-100",
                "production_line": "一号线",
                "status": "idle",
            },
        )
    ).json()["data"]

    response = await client.patch(
        f"/api/ai/mes/equipments/{equipment['id']}",
        headers=auth_headers(tokens),
        json={"status": "in_use"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "in_use"


async def test_create_production_log(client: AsyncClient):
    tokens = await login(client)
    admin_id = await user_id_by_name("admin")
    order = (await create_order(client, tokens)).json()["data"]
    url = f"/api/ai/mes/work-orders/{order['id']}"

    await client.patch(url, headers=auth_headers(tokens), json={"status": "released"})
    await client.patch(url, headers=auth_headers(tokens), json={"status": "in_progress"})

    response = await client.post(
        f"{url}/logs",
        headers=auth_headers(tokens),
        json={"quantity": 5, "remark": "第一班完成"},
    )
    assert response.status_code == 201
    log = response.json()["data"]
    assert float(log["quantity"]) == 5.0
    assert log["work_order_no"] == order["work_order_no"]


async def test_production_log_cannot_exceed_order_quantity(client: AsyncClient):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]
    url = f"/api/ai/mes/work-orders/{order['id']}"

    await client.patch(
        url, headers=auth_headers(tokens), json={"status": "released"}
    )
    await client.patch(
        url, headers=auth_headers(tokens), json={"status": "in_progress"}
    )

    first = await client.post(
        f"{url}/logs", headers=auth_headers(tokens), json={"quantity": 6}
    )
    assert first.status_code == 201

    # 6 + 5 > 10，超出工单数量
    overflow = await client.post(
        f"{url}/logs", headers=auth_headers(tokens), json={"quantity": 5}
    )
    assert overflow.status_code == 400

    # 补齐到 10 允许
    rest = await client.post(
        f"{url}/logs", headers=auth_headers(tokens), json={"quantity": 4}
    )
    assert rest.status_code == 201


async def test_complete_after_full_reporting_needs_no_confirmation(
    client: AsyncClient,
):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]
    url = f"/api/ai/mes/work-orders/{order['id']}"

    await client.patch(
        url, headers=auth_headers(tokens), json={"status": "released"}
    )
    await client.patch(
        url, headers=auth_headers(tokens), json={"status": "in_progress"}
    )
    await client.post(
        f"{url}/logs", headers=auth_headers(tokens), json={"quantity": 10}
    )

    response = await client.patch(
        url, headers=auth_headers(tokens), json={"status": "completed"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["status"] == "completed"


async def test_cannot_create_log_for_non_in_progress_order(client: AsyncClient):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]

    response = await client.post(
        f"/api/ai/mes/work-orders/{order['id']}/logs",
        headers=auth_headers(tokens),
        json={"quantity": 5},
    )
    assert response.status_code == 400


async def test_query_production_logs(client: AsyncClient):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]
    url = f"/api/ai/mes/work-orders/{order['id']}"

    await client.patch(url, headers=auth_headers(tokens), json={"status": "released"})
    await client.patch(url, headers=auth_headers(tokens), json={"status": "in_progress"})

    for i in range(3):
        await client.post(
            f"{url}/logs",
            headers=auth_headers(tokens),
            json={"quantity": 2, "remark": f"班次{i}"},
        )

    response = await client.get(f"{url}/logs", headers=auth_headers(tokens))
    assert response.status_code == 200
    logs = response.json()["data"]
    assert len(logs) == 3
    total_qty = sum(float(log["quantity"]) for log in logs)
    assert total_qty == 6.0
