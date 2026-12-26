import asyncio
import json
import socket
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
import uvicorn
from httpx import AsyncClient

from app.agent import graph, tools
from app.api.runs import sanitize_citations, used_sources
from app.main import app
from app.services.runs import run_registry
from tests.conftest import (
    auth_headers,
    login,
    message_contents,
    use_fake_llm,
)


@pytest_asyncio.fixture
async def live_client(client: AsyncClient) -> AsyncIterator[AsyncClient]:
    """ASGITransport may buffer a stream, so cancellation is tested over real HTTP."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            lifespan="off",
            log_level="warning",
        )
    )
    serve_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    # trust_env=False：避免本机系统代理拦截 127.0.0.1 的测试流量。
    async with AsyncClient(
        base_url=f"http://127.0.0.1:{port}", trust_env=False
    ) as http_client:
        yield http_client
    server.should_exit = True
    await serve_task


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch):
    use_fake_llm(monkeypatch, ("你好", "，", "世界"), usage=(12, 3))


@pytest.fixture
def slow_llm(monkeypatch: pytest.MonkeyPatch):
    use_fake_llm(monkeypatch, ("字",) * 200, delay=0.02)


def parse_events(lines: list[str]) -> list[dict]:
    events = []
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
        elif line.startswith("id: "):
            current["id"] = int(line.removeprefix("id: "))
        elif line.startswith("data: "):
            data_lines.append(line.removeprefix("data: "))
    return events


async def collect_stream(
    client: AsyncClient, tokens: dict, payload: dict
) -> list[dict]:
    lines: list[str] = []
    async with client.stream(
        "POST",
        "/api/ai/runs/stream",
        headers=auth_headers(tokens),
        json=payload,
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["x-accel-buffering"] == "no"
        async for line in response.aiter_lines():
            lines.append(line)
    return parse_events(lines)


async def collect_resume(
    client: AsyncClient, tokens: dict, run_id: str, decision: str
) -> list[dict]:
    lines: list[str] = []
    async with client.stream(
        "POST",
        f"/api/ai/runs/{run_id}/resume",
        headers=auth_headers(tokens),
        json={"decision": decision},
    ) as response:
        assert response.status_code == 200
        async for line in response.aiter_lines():
            lines.append(line)
    return parse_events(lines)


async def test_stream_persists_conversation_and_messages(
    client: AsyncClient, fake_llm
):
    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "你好，SSE"})

    assert events[0]["event"] == "run.started"
    started = events[0]["data"]
    assert started["conversation_id"] > 0
    assert started["message_id"] > 0
    assert started["conversation_title"] == "你好，SSE"
    assert [event["id"] for event in events] == list(range(1, len(events) + 1))

    deltas = [event for event in events if event["event"] == "message.delta"]
    assert "".join(event["data"]["delta"] for event in deltas) == "你好，世界"
    usage = [event for event in events if event["event"] == "usage"]
    assert usage[-1]["data"] == {"tokens_in": 12, "tokens_out": 3}
    assert events[-1]["event"] == "run.completed"
    assert events[-1]["data"] == {"finish_reason": "stop"}
    assert not await run_registry.contains(started["run_id"])

    messages = await client.get(
        f"/api/ai/conversations/{started['conversation_id']}/messages",
        headers=auth_headers(tokens),
    )
    data = messages.json()["data"]
    assert [item["role"] for item in data] == ["user", "assistant"]
    assert data[0]["content"] == "你好，SSE"
    assert data[1]["content"] == "你好，世界"
    assert data[1]["status"] == "complete"

    conversations = await client.get(
        "/api/ai/conversations", headers=auth_headers(tokens)
    )
    assert conversations.json()["data"][0]["id"] == started["conversation_id"]


async def test_stream_appends_to_existing_conversation(
    client: AsyncClient, fake_llm
):
    tokens = await login(client)
    first = await collect_stream(client, tokens, {"content": "第一轮"})
    conversation_id = first[0]["data"]["conversation_id"]

    second = await collect_stream(
        client,
        tokens,
        {"content": "第二轮", "conversation_id": conversation_id},
    )
    assert second[0]["data"]["conversation_id"] == conversation_id
    # 首轮对话标题不会被第二轮覆盖
    assert second[0]["data"]["conversation_title"] == "第一轮"

    messages = await client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(tokens),
    )
    roles = [item["role"] for item in messages.json()["data"]]
    assert roles == ["user", "assistant", "user", "assistant"]


async def test_regenerate_replaces_previous_answer(
    client: AsyncClient, fake_llm, monkeypatch: pytest.MonkeyPatch
):
    tokens = await login(client)
    first = await collect_stream(client, tokens, {"content": "请回答问题"})
    conversation_id = first[0]["data"]["conversation_id"]

    def second_stream_check(messages):
        # 重新生成时历史中不应包含上一轮回答，也不应重复用户消息
        contents = message_contents(messages)
        assert contents[-1] == "请回答问题"
        assert contents.count("请回答问题") == 1

    use_fake_llm(
        monkeypatch,
        ("新的回答",),
        usage=(1, 1),
        check=second_stream_check,
    )
    await collect_stream(
        client,
        tokens,
        {"content": "请回答问题", "conversation_id": conversation_id, "regenerate": True},
    )

    messages = await client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(tokens),
    )
    data = messages.json()["data"]
    assert [item["role"] for item in data] == ["user", "assistant"]
    assert data[-1]["content"] == "新的回答"


async def test_cancel_stops_generation_and_enforces_ownership(
    client: AsyncClient, live_client: AsyncClient, slow_llm
):
    admin = await login(client, "admin")
    common = await login(client, "common")
    lines = []
    run_id = None
    conversation_id = None
    async with live_client.stream(
        "POST",
        "/api/ai/runs/stream",
        headers=auth_headers(admin),
        json={"content": "需要取消的回答"},
    ) as response:
        async for line in response.aiter_lines():
            lines.append(line)
            if line.startswith("data: ") and '"run_id"' in line:
                started = json.loads(line.removeprefix("data: "))
                run_id = started["run_id"]
                conversation_id = started["conversation_id"]
                forbidden = await live_client.post(
                    f"/api/ai/runs/{run_id}/cancel", headers=auth_headers(common)
                )
                assert forbidden.status_code == 403
                cancelled = await live_client.post(
                    f"/api/ai/runs/{run_id}/cancel", headers=auth_headers(admin)
                )
                assert cancelled.status_code == 200
                assert cancelled.json()["data"]["status"] == "cancelling"

    events = parse_events(lines)
    assert events[-1]["event"] == "run.completed"
    assert events[-1]["data"] == {"finish_reason": "cancelled"}
    assert not await run_registry.contains(run_id)

    messages = await live_client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(admin),
    )
    data = messages.json()["data"]
    assert data[-1]["role"] == "assistant"
    assert data[-1]["status"] == "cancelled"
    assert len(data[-1]["content"]) < 200


async def test_stream_reports_missing_llm_key(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    use_fake_llm(monkeypatch, (), error=True)
    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "hi"})
    assert events[-1]["event"] == "run.error"
    assert events[-1]["data"]["code"] == "LLM_NOT_CONFIGURED"


async def test_stream_requires_authentication(client: AsyncClient):
    response = await client.post("/api/ai/runs/stream", json={"content": "test"})
    assert response.status_code == 401


async def test_cancelling_unknown_run_returns_404(client: AsyncClient):
    tokens = await login(client)
    response = await client.post(
        "/api/ai/runs/not-found/cancel", headers=auth_headers(tokens)
    )
    assert response.status_code == 404


async def test_ai_rate_limit_is_per_user(client: AsyncClient):
    admin = await login(client, "admin")
    common = await login(client, "common")
    for _ in range(20):
        response = await client.post(
            "/api/ai/runs/not-found/cancel", headers=auth_headers(admin)
        )
        assert response.status_code == 404
    limited = await client.post(
        "/api/ai/runs/not-found/cancel", headers=auth_headers(admin)
    )
    assert limited.status_code == 429
    # 另一个用户不受影响，说明限流按用户而不是按 IP。
    other = await client.post(
        "/api/ai/runs/not-found/cancel", headers=auth_headers(common)
    )
    assert other.status_code == 404


@pytest.fixture
def fake_sources(monkeypatch: pytest.MonkeyPatch):
    async def search(session, query, top_k=None):
        return [
            {
                "document_id": 1,
                "chunk_id": 1,
                "filename": "设备保养规范.txt",
                "page": 1,
                "snippet": "每 500 小时更换切削液滤芯",
                "similarity": 0.9,
            }
        ]

    monkeypatch.setattr("app.api.runs.search_knowledge", search)


def fake_llm_reply(monkeypatch: pytest.MonkeyPatch, text: str):
    use_fake_llm(monkeypatch, (text,), usage=(1, 1))


async def test_citation_is_hidden_when_answer_does_not_reference_sources(
    client: AsyncClient, fake_sources, monkeypatch: pytest.MonkeyPatch
):
    fake_llm_reply(monkeypatch, "工单 WO-1 当前是草稿状态。")
    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "请简单介绍一下"})

    assert all(event["event"] != "citation" for event in events)
    messages = await client.get(
        f"/api/ai/conversations/{events[0]['data']['conversation_id']}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in messages.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["parts"] is None


async def test_citation_is_emitted_when_answer_references_sources(
    client: AsyncClient, fake_sources, monkeypatch: pytest.MonkeyPatch
):
    fake_llm_reply(monkeypatch, "每 500 小时更换切削液滤芯[1]。")
    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "多久换滤芯？"})

    citation = next(
        event for event in events if event["event"] == "citation"
    )
    assert len(citation["data"]["sources"]) == 1
    messages = await client.get(
        f"/api/ai/conversations/{events[0]['data']['conversation_id']}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in messages.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["parts"]["sources"][0]["filename"] == "设备保养规范.txt"


async def test_graph_engine_keeps_sse_contract(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    async def fake_graph(history, content, sources, *, run_id, user_id, permissions):
        yield graph.ToolCallEvent(
            tool_call_id="call_1",
            name="mes_equipment_query",
            args={"status": "idle"},
        )
        yield graph.ToolResultEvent(
            tool_call_id="call_1",
            name="mes_equipment_query",
            status="success",
            summary="1 台",
            duration_ms=6,
        )
        yield graph.LLMChunk(content="空闲设备共 1 台")
        yield graph.LLMChunk(finish_reason="stop", tokens_in=9, tokens_out=4)

    monkeypatch.setattr(
        "app.api.runs.agent_graph.stream_agent_graph", fake_graph
    )

    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "有哪些设备空闲"})
    names = [event["event"] for event in events]
    assert names[:3] == ["run.started", "tool.call", "tool.result"]
    assert names[-1] == "run.completed"
    deltas = [event for event in events if event["event"] == "message.delta"]
    assert "".join(event["data"]["delta"] for event in deltas) == "空闲设备共 1 台"

    messages = await client.get(
        f"/api/ai/conversations/{events[0]['data']['conversation_id']}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in messages.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["parts"]["tools"][0]["status"] == "success"


CREATE_CALL = {
    "id": "call_write_1",
    "name": "mes_work_order_create",
    "args": {
        "product_code": "P-001",
        "product_name": "测试产品",
        "quantity": 2,
    },
}


def patch_write_execute(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    calls: list[tuple] = []

    async def fake_execute(run_id, tool_call_id, name, args, user_id, permissions):
        calls.append((name, dict(args)))
        return tools.ToolExecution(
            result={"id": 1, "product_code": "P-001"},
            status="success",
            error=None,
            duration_ms=2,
        )

    monkeypatch.setattr("app.agent.tools.execute_tool", fake_execute)
    return calls


def test_used_sources_only_keeps_cited_sources():
    sources = [
        {"chunk_id": index, "filename": f"{index}.pdf", "snippet": "x"}
        for index in range(1, 6)
    ]
    used = used_sources("依据 [2] 和 [4]，忽略 [9]", sources)
    assert [(item["ref_index"], item["chunk_id"]) for item in used] == [
        (2, 2),
        (4, 4),
    ]
    assert used_sources("没有引用标记", sources) == []


def test_sanitize_citations_removes_out_of_range_markers():
    sources = [{"chunk_id": 1}, {"chunk_id": 2}]
    assert sanitize_citations("见 [1] 与 [2]，[3][0]忽略", sources) == (
        "见 [1] 与 [2]，忽略"
    )


async def test_write_tool_pauses_and_reject_does_not_execute(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    calls = patch_write_execute(monkeypatch)
    use_fake_llm(
        monkeypatch,
        ("已取消该操作",),
        usage=(5, 2),
        intent="mes_write",
        tool_calls=[CREATE_CALL],
    )
    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "帮我创建一个测试工单"})
    names = [event["event"] for event in events]
    assert "run.paused" in names
    assert "run.completed" not in names
    assert calls == []

    paused = next(
        event["data"] for event in events if event["event"] == "run.paused"
    )
    assert paused["name"] == "mes_work_order_create"
    assert paused["args"] == CREATE_CALL["args"]
    run_id = paused["run_id"]
    conversation_id = paused["conversation_id"]

    stored = await client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in stored.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["status"] == "paused"
    assert assistant["parts"]["tools"][0]["status"] == "pending"
    assert assistant["parts"]["pause"]["run_id"] == run_id

    resumed = await collect_resume(client, tokens, run_id, "reject")
    resumed_names = [event["event"] for event in resumed]
    assert resumed_names[0] == "run.started"
    assert resumed_names[-1] == "run.completed"
    result = next(
        event["data"] for event in resumed if event["event"] == "tool.result"
    )
    assert result["status"] == "rejected"
    assert calls == []

    stored = await client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in stored.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["status"] == "complete"
    assert assistant["parts"]["tools"][0]["status"] == "rejected"
    assert "pause" not in assistant["parts"]
    assert "已取消该操作" in assistant["content"]


async def test_write_tool_pauses_and_accept_executes_once(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    calls = patch_write_execute(monkeypatch)
    use_fake_llm(
        monkeypatch,
        ("已创建工单",),
        usage=(5, 2),
        intent="mes_write",
        tool_calls=[CREATE_CALL],
    )
    tokens = await login(client)
    events = await collect_stream(client, tokens, {"content": "帮我创建一个测试工单"})
    paused = next(
        event["data"] for event in events if event["event"] == "run.paused"
    )
    run_id = paused["run_id"]
    conversation_id = paused["conversation_id"]
    assert calls == []

    resumed = await collect_resume(client, tokens, run_id, "accept")
    resumed_names = [event["event"] for event in resumed]
    assert "tool.call" in resumed_names
    assert "tool.result" in resumed_names
    assert resumed_names[-1] == "run.completed"
    assert calls == [("mes_work_order_create", CREATE_CALL["args"])]
    result = next(
        event["data"] for event in resumed if event["event"] == "tool.result"
    )
    assert result["status"] == "success"

    stored = await client.get(
        f"/api/ai/conversations/{conversation_id}/messages",
        headers=auth_headers(tokens),
    )
    assistant = [
        item for item in stored.json()["data"] if item["role"] == "assistant"
    ][-1]
    assert assistant["status"] == "complete"
    assert assistant["parts"]["tools"][0]["status"] == "success"
    assert "pause" not in assistant["parts"]
    assert "已创建工单" in assistant["content"]

    # 已完成的运行不能重复恢复
    again = await client.post(
        f"/api/ai/runs/{run_id}/resume",
        headers=auth_headers(tokens),
        json={"decision": "accept"},
    )
    assert again.status_code == 409
