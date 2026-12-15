import json

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.agent import llm, tools
from app.db.session import SessionLocal
from app.models.mes import ToolCall
from app.models.user import User
from tests.conftest import auth_headers, login
from tests.test_mes import create_order, user_id_by_name


def test_tool_registry_respects_roles():
    admin_tools = {spec.name for spec in tools.available_tools(["admin"])}
    common_tools = {spec.name for spec in tools.available_tools(["common"])}
    assert admin_tools == {
        "mes_work_order_query",
        "mes_work_order_create",
        "mes_work_order_update",
        "mes_work_order_close",
        "mes_equipment_query",
        "mes_production_log_query",
    }
    assert common_tools == {
        "mes_work_order_query",
        "mes_equipment_query",
        "mes_production_log_query",
    }


@pytest.fixture
def tool_llm(monkeypatch: pytest.MonkeyPatch):
    async def stream(messages, **kwargs):
        if any(message.get("role") == "tool" for message in messages):
            yield llm.LLMChunk(content="查询完成")
            yield llm.LLMChunk(finish_reason="stop", tokens_in=10, tokens_out=2)
            return
        yield llm.LLMChunk(
            finish_reason="tool_calls",
            tool_calls=[
                {
                    "id": "call_test_1",
                    "name": "mes_work_order_query",
                    "arguments": json.dumps({"limit": 5}),
                }
            ],
        )

    monkeypatch.setattr(llm, "stream_chat_completion", stream)


async def collect_events(
    client: AsyncClient, tokens: dict, content: str
) -> list[dict]:
    lines: list[str] = []
    async with client.stream(
        "POST",
        "/api/ai/runs/stream",
        headers=auth_headers(tokens),
        json={"content": content},
    ) as response:
        assert response.status_code == 200
        async for line in response.aiter_lines():
            lines.append(line)
    events: list[dict] = []
    current: dict = {}
    data_lines: list[str] = []
    for line in [*lines, ""]:
        if line == "":
            if data_lines:
                current["data"] = json.loads("\n".join(data_lines))
                events.append(current)
            current = {}
            data_lines = []
        elif line.startswith("event: "):
            current["event"] = line.removeprefix("event: ")
        elif line.startswith("data: "):
            data_lines.append(line.removeprefix("data: "))
    return events


async def test_ai_update_tool_cannot_bypass_short_completion(client: AsyncClient):
    tokens = await login(client)
    order = (await create_order(client, tokens)).json()["data"]
    url = f"/api/ai/mes/work-orders/{order['id']}"
    await client.patch(
        url, headers=auth_headers(tokens), json={"status": "released"}
    )
    await client.patch(
        url, headers=auth_headers(tokens), json={"status": "in_progress"}
    )

    admin_id = await user_id_by_name("admin")
    spec = tools.TOOL_REGISTRY["mes_work_order_update"]
    async with SessionLocal() as session:
        admin = await session.get(User, admin_id)
        # AI 工具参数里即使塞了 confirm_short 也必须被忽略，完工仍被报工校验拦住
        with pytest.raises(Exception) as excinfo:
            await spec.handler(
                session,
                admin,
                {
                    "work_order_no": order["work_order_no"],
                    "status": "completed",
                    "confirm_short": True,
                },
            )
    assert "未达工单数量" in str(excinfo.value)

    detail = await client.get(url, headers=auth_headers(tokens))
    assert detail.json()["data"]["status"] == "in_progress"


async def test_tool_loop_emits_events_and_persists(
    client: AsyncClient, tool_llm
):
    tokens = await login(client)
    events = await collect_events(client, tokens, "查一下最近的工单")
    names = [event["event"] for event in events]
    assert "tool.call" in names
    assert "tool.result" in names

    tool_call = next(event for event in events if event["event"] == "tool.call")
    assert tool_call["data"]["name"] == "mes_work_order_query"
    assert tool_call["data"]["args"] == {"limit": 5}

    result = next(event for event in events if event["event"] == "tool.result")
    assert result["data"]["status"] == "success"

    started = events[0]["data"]
    async with SessionLocal() as session:
        stored = await session.execute(
            select(ToolCall).where(ToolCall.run_id == started["run_id"])
        )
        rows = list(stored.scalars().all())
    assert len(rows) == 1
    assert rows[0].name == "mes_work_order_query"
    assert rows[0].status == "success"

    conversation_id = started["conversation_id"]
    messages = await client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in messages.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["parts"]["tools"][0]["name"] == "mes_work_order_query"
