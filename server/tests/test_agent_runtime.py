import json

import pytest

from app.agent import llm, runtime, tools
from app.models.conversation import Message

ADMIN_SPECS = tools.available_tools(["admin"])
READ_ONLY_TOOL_NAMES = {
    "mes_work_order_query",
    "mes_equipment_query",
    "mes_production_log_query",
}


@pytest.mark.parametrize(
    "content",
    [
        "现在完工的工单有几条",
        "看下有几个完工工单",
        "现在有哪些设备",
        "再查询 现在完工的工单有几条",
        "查一下 WO-20261213-003 的报工记录",
        "查询一下工单",
        "查一下已关闭的工单",
    ],
)
def test_needs_live_business_tool_true(content: str):
    assert runtime.needs_live_business_tool(content, [], ADMIN_SPECS)


@pytest.mark.parametrize(
    "content",
    [
        "解释一下 MES 生产工单的状态流转",
        "工单状态有哪些",
        "新建工单",
        "帮我建个工单",
        "帮我关闭 WO-20261213-003 工单",
        "关闭 WO-20261213-003",
        "你好",
        "晚上吃什么",
    ],
)
def test_needs_live_business_tool_false(content: str):
    assert not runtime.needs_live_business_tool(content, [], ADMIN_SPECS)


def test_follow_up_after_tool_call_needs_live_tool():
    history = [
        Message(
            role="assistant",
            content="最近的工单如下",
            parts={"tools": [{"name": "mes_work_order_query"}]},
        )
    ]
    assert runtime.needs_live_business_tool("那现在呢", history, ADMIN_SPECS)
    assert not runtime.needs_live_business_tool("那现在呢", [], ADMIN_SPECS)


def test_common_role_also_gets_live_tool_guard():
    common_specs = tools.available_tools(["common"])
    assert runtime.needs_live_business_tool(
        "现在完工的工单有几条", [], common_specs
    )


def test_first_round_tooling_uses_read_only_tools_for_business_query():
    specs, choice = runtime.first_round_tooling(
        "现在完工的工单有几条", [], ADMIN_SPECS
    )
    assert choice == "required"
    assert {spec.name for spec in specs} == READ_ONLY_TOOL_NAMES


def test_first_round_tooling_keeps_auto_for_chat():
    specs, choice = runtime.first_round_tooling("你好", [], ADMIN_SPECS)
    assert choice == "auto"
    assert specs == ADMIN_SPECS


def test_build_chat_payload_disables_thinking_and_uses_tool_choice():
    tool_payload = [{"type": "function", "function": {"name": "demo"}}]
    payload = llm.build_chat_payload(
        [{"role": "user", "content": "hi"}],
        tools=tool_payload,
        tool_choice="required",
    )
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["tools"] == tool_payload
    assert payload["tool_choice"] == "required"


async def test_stream_agent_forces_tool_call_first_round(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[dict] = []

    async def fake_stream(messages, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            yield llm.LLMChunk(
                finish_reason="tool_calls",
                tool_calls=[
                    {
                        "id": "call_1",
                        "name": "mes_work_order_query",
                        "arguments": json.dumps({"status": "completed"}),
                    }
                ],
            )
        else:
            yield llm.LLMChunk(content="已完工工单共 2 条")
            yield llm.LLMChunk(finish_reason="stop")

    async def fake_execute(run_id, tool_call_id, name, args, user_id, roles):
        return tools.ToolExecution(
            result={"total": 2, "items": []},
            status="success",
            error=None,
            duration_ms=1,
        )

    monkeypatch.setattr(llm, "stream_chat_completion", fake_stream)
    monkeypatch.setattr(tools, "execute_tool", fake_execute)

    events = [
        item
        async for item in runtime.stream_agent(
            [],
            "现在完工的工单有几条",
            None,
            run_id="run_1",
            user_id=1,
            roles=["admin"],
        )
    ]

    assert calls[0]["tool_choice"] == "required"
    assert {
        tool["function"]["name"] for tool in calls[0]["tools"]
    } == READ_ONLY_TOOL_NAMES
    assert calls[1]["tool_choice"] == "auto"
    assert len(calls[1]["tools"]) == len(ADMIN_SPECS)
    contents = [
        item.content
        for item in events
        if isinstance(item, llm.LLMChunk) and item.content
    ]
    assert "已完工工单共 2 条" in contents


async def test_stream_agent_keeps_auto_for_chat(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[dict] = []

    async def fake_stream(messages, **kwargs):
        calls.append(kwargs)
        yield llm.LLMChunk(content="你好")
        yield llm.LLMChunk(finish_reason="stop")

    monkeypatch.setattr(llm, "stream_chat_completion", fake_stream)
    events = [
        item
        async for item in runtime.stream_agent(
            [],
            "你好",
            None,
            run_id="run_2",
            user_id=1,
            roles=["admin"],
        )
    ]

    assert calls[0]["tool_choice"] == "auto"
    assert len(calls[0]["tools"]) == len(ADMIN_SPECS)
    assert any(isinstance(item, llm.LLMChunk) for item in events)


async def test_stream_agent_errors_when_required_tool_not_called(
    monkeypatch: pytest.MonkeyPatch,
):
    async def fake_stream(messages, **kwargs):
        yield llm.LLMChunk(content="编造的数据")
        yield llm.LLMChunk(finish_reason="stop")

    monkeypatch.setattr(llm, "stream_chat_completion", fake_stream)
    with pytest.raises(llm.LLMRequestError):
        async for _ in runtime.stream_agent(
            [],
            "现在完工的工单有几条",
            None,
            run_id="run_3",
            user_id=1,
            roles=["admin"],
        ):
            pass
