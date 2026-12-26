from typing import Any

import pytest

from app.agent import graph, tools
from app.models.conversation import Message

ADMIN_SPECS = tools.available_tools(["*:*:*"])


def test_fallback_intent_routes_write_and_query():
    assert graph.fallback_intent("帮我关闭 WO-1 工单", [], ADMIN_SPECS, False) == (
        "mes_write"
    )
    assert graph.fallback_intent("现在完工的工单有几条", [], ADMIN_SPECS, False) == (
        "mes_query"
    )
    assert graph.fallback_intent("晚上吃什么", [], ADMIN_SPECS, False) == "chat"
    assert graph.fallback_intent("晚上吃什么", [], ADMIN_SPECS, True) == "knowledge"


def test_initial_messages_maps_roles_and_injects_sources():
    history = [Message(role="user", content="上一轮"), Message(
        role="assistant", content="上一轮回答"
    )]
    sources = [
        {
            "document_id": 1,
            "filename": "设备保养规范.txt",
            "page": 3,
            "snippet": "每 500 小时更换切削液滤芯",
            "similarity": 0.9,
        }
    ]
    messages = graph.initial_messages(history, "多久换滤芯", sources)
    kinds = [message.type for message in messages]
    assert kinds == ["system", "system", "human", "ai", "human"]
    assert "切削液滤芯" in messages[1].content
    assert messages[-1].content == "多久换滤芯"


def test_initial_messages_skips_knowledge_block_without_sources():
    messages = graph.initial_messages([], "你好", None)
    assert [message.type for message in messages] == ["system", "human"]


class FakeChunk:
    def __init__(self, text: str = "", usage: dict[str, Any] | None = None):
        self.text = text
        self.usage_metadata = usage


class FakeGraph:
    def __init__(self, events: list[tuple[str, Any]]):
        self.events = events

    async def astream(self, state, config=None, stream_mode=None):
        for item in self.events:
            yield item


async def _collect(monkeypatch: pytest.MonkeyPatch, events):
    monkeypatch.setattr(
        graph, "build_graph", lambda **kwargs: FakeGraph(events)
    )
    return [
        item
        async for item in graph.stream_agent_graph(
            [],
            "现在完工的工单有几条",
            None,
            run_id="run_1",
            user_id=1,
            permissions=["*:*:*"],
        )
    ]


async def test_stream_agent_graph_maps_events(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    graph.get_settings.cache_clear()
    events = [
        (
            "custom",
            {
                "kind": "tool_call",
                "tool_call_id": "call_1",
                "name": "mes_work_order_query",
                "args": {"status": "completed"},
            },
        ),
        (
            "custom",
            {
                "kind": "tool_result",
                "tool_call_id": "call_1",
                "name": "mes_work_order_query",
                "status": "success",
                "summary": "已完工 2 条",
                "duration_ms": 3,
            },
        ),
        (
            "messages",
            (FakeChunk("共 2 条"), {"langgraph_node": "agent"}),
        ),
        (
            "messages",
            (FakeChunk(""), {"langgraph_node": "router"}),
        ),
        (
            "messages",
            (FakeChunk("", {"input_tokens": 10, "output_tokens": 5}),
             {"langgraph_node": "generate"}),
        ),
    ]
    items = await _collect(monkeypatch, events)
    graph.get_settings.cache_clear()

    assert isinstance(items[0], graph.ToolCallEvent)
    assert items[0].args == {"status": "completed"}
    assert isinstance(items[1], graph.ToolResultEvent)
    assert items[1].duration_ms == 3
    chunks = [item for item in items if isinstance(item, graph.LLMChunk)]
    assert [chunk.content for chunk in chunks if chunk.content] == ["共 2 条"]
    # 路由节点的 token 不外泄，只保留 usage
    assert chunks[-1].content is None
    assert (chunks[-1].tokens_in, chunks[-1].tokens_out) == (10, 5)


async def test_stream_agent_graph_requires_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    graph.get_settings.cache_clear()
    with pytest.raises(graph.LLMConfigError):
        async for _ in graph.stream_agent_graph(
            [], "你好", None, run_id="run_2", user_id=1, permissions=["*:*:*"]
        ):
            pass
    graph.get_settings.cache_clear()


class ScriptedModel:
    """替身模型：固定返回脚本化回复，用来验证真实状态图拓扑。"""

    def __init__(self, replies: list[Any]):
        self.replies = list(replies)
        self.bound: list[dict[str, Any]] = []

    def bind_tools(self, tool_payload, **kwargs):
        self.bound.append(
            {
                "names": [item["function"]["name"] for item in tool_payload],
                "tool_choice": kwargs.get("tool_choice"),
            }
        )
        return self

    def with_structured_output(self, schema, **kwargs):
        return _StructuredStub(schema)

    async def ainvoke(self, messages, config=None):
        return self.replies.pop(0)


class _StructuredStub:
    def __init__(self, schema):
        self.schema = schema

    async def ainvoke(self, messages, config=None):
        return self.schema(intent="mes_query")


async def test_graph_runs_tool_loop_with_real_state_graph(
    monkeypatch: pytest.MonkeyPatch,
):
    from langchain_core.messages import AIMessage

    model = ScriptedModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "mes_work_order_query",
                        "args": {"status": "completed"},
                        "id": "call_1",
                    }
                ],
            ),
            AIMessage(content="已完工工单共 2 条"),
        ]
    )
    executed: list[str] = []

    async def fake_execute(run_id, tool_call_id, name, args, user_id, permissions):
        executed.append(name)
        return tools.ToolExecution(
            result={"total": 2, "items": []},
            status="success",
            error=None,
            duration_ms=1,
        )

    monkeypatch.setattr(graph, "chat_model", lambda model=None: model_double)
    monkeypatch.setattr(tools, "execute_tool", fake_execute)
    model_double = model
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    graph.get_settings.cache_clear()

    items = [
        item
        async for item in graph.stream_agent_graph(
            [],
            "现在完工的工单有几条",
            None,
            run_id="run_3",
            user_id=1,
            permissions=["*:*:*"],
        )
    ]
    graph.get_settings.cache_clear()

    # 首轮强制只读工具
    assert model.bound[0]["tool_choice"] == "required"
    assert set(model.bound[0]["names"]) == {
        "mes_work_order_query",
        "mes_equipment_query",
        "mes_production_log_query",
    }
    assert executed == ["mes_work_order_query"]
    tool_calls = [
        item for item in items if isinstance(item, graph.ToolCallEvent)
    ]
    tool_results = [
        item for item in items if isinstance(item, graph.ToolResultEvent)
    ]
    assert tool_calls[0].tool_call_id == "call_1"
    assert tool_results[0].status == "success"

