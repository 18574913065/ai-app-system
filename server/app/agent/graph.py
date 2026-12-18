"""LangGraph 版智能体编排：意图路由 → 工具循环 → 流式生成。

对外产出与 runtime.stream_agent 相同的事件类型，SSE 层无需感知引擎差异。
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any, Literal, TypedDict
from uuid import uuid4

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from openai import APIError
from pydantic import BaseModel, Field

from app.agent import llm, tools
from app.agent.runtime import (
    WRITE_PATTERNS,
    ToolCallEvent,
    ToolResultEvent,
    build_messages,
    needs_live_business_tool,
    tool_message_text,
)
from app.core.config import get_settings
from app.models.conversation import Message

logger = logging.getLogger(__name__)

Intent = Literal["chat", "knowledge", "mes_query", "mes_write"]
BUSINESS_INTENTS = ("mes_query", "mes_write")
# 只有这两个节点产生的 token 才透传给前端，路由节点的结构化调用不外泄。
STREAM_NODES = ("agent", "generate")


class IntentDecision(BaseModel):
    """路由节点的结构化输出。"""

    intent: Intent
    reason: str = Field(default="", description="一句话判定理由")


ROUTER_PROMPT = """你是意图分类器，只判断用户最新一句话走哪条路径：
- mes_query：询问工单、设备、报工的实时数据，例如状态、数量、列表、进度、负责人、是否空闲
- mes_write：要求新建、修改、指派、下达、关闭、删除工单或设备
- knowledge：询问制度、规范、流程、操作手册等文档型知识
- chat：闲聊、概念解释、与实时业务数据无关的问题
当前账号可用业务工具：{tools}
历史对话中刚调用过业务工具时，用户的简短追问同样判为 mes_query。"""


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    intent: str
    rounds: int
    pending_calls: list[dict[str, Any]]


@dataclass
class ToolConfirmEvent:
    """写操作等待用户确认，前端渲染确认卡片后调用 resume 接口。"""

    tool_call_id: str
    name: str
    args: dict[str, Any]


# 单 API worker 部署，用进程内 checkpointer 保存暂停中的状态图。
_checkpointer = InMemorySaver()


async def has_checkpoint(run_id: str) -> bool:
    return (
        await _checkpointer.aget_tuple({"configurable": {"thread_id": run_id}})
        is not None
    )


async def _release_thread(run_id: str) -> None:
    try:
        await _checkpointer.adelete_thread(run_id)
    except Exception:  # noqa: BLE001
        logger.warning("清理状态图 checkpoint 失败", extra={"run_id": run_id})


def chat_model(model: str | None = None) -> ChatOpenAI:
    """DeepSeek 走 OpenAI 兼容协议，思考模式必须显式关闭。

    客户端按模型名复用：每次调用新建 httpx 客户端会出现偶发 TLS 握手失败。
    """
    settings = get_settings()
    if not settings.deepseek_api_key:
        raise llm.LLMConfigError("服务端未配置 DEEPSEEK_API_KEY")
    return _cached_model(model or settings.deepseek_chat_model)


@lru_cache(maxsize=8)
def _cached_model(model_name: str) -> ChatOpenAI:
    settings = get_settings()
    return ChatOpenAI(
        model=model_name,
        api_key=settings.deepseek_api_key,
        base_url=settings.deepseek_base_url,
        temperature=settings.chat_temperature,
        max_tokens=settings.chat_max_tokens,
        timeout=settings.run_timeout_seconds,
        max_retries=2,
        stream_usage=True,
        extra_body={"thinking": {"type": "disabled"}},
    )


def initial_messages(
    history: list[Message],
    user_content: str,
    sources: list[dict[str, Any]] | None,
) -> list[BaseMessage]:
    """复用 runtime.build_messages 的提示词与历史裁剪规则。"""
    converted: list[BaseMessage] = []
    for item in build_messages(history, user_content, sources):
        role = item["role"]
        if role == "system":
            converted.append(SystemMessage(item["content"]))
        elif role == "assistant":
            converted.append(AIMessage(item["content"]))
        else:
            converted.append(HumanMessage(item["content"]))
    return converted


def fallback_intent(
    text: str,
    history: list[Message],
    specs: list[tools.ToolSpec],
    has_knowledge: bool,
) -> str:
    """路由模型不可用时的确定性兜底，沿用旧链路的正则与关键词判断。"""
    if any(pattern.search(text) for pattern in WRITE_PATTERNS):
        return "mes_write"
    if needs_live_business_tool(text, history, specs):
        return "mes_query"
    return "knowledge" if has_knowledge else "chat"


def router_input(
    text: str, history: list[Message], specs: list[tools.ToolSpec]
) -> list[BaseMessage]:
    names = ", ".join(spec.name for spec in specs) or "无"
    messages: list[BaseMessage] = [
        SystemMessage(ROUTER_PROMPT.format(tools=names))
    ]
    for message in history[-3:]:
        if message.role == "assistant":
            messages.append(AIMessage(message.content))
        elif message.role == "user":
            messages.append(HumanMessage(message.content))
    messages.append(HumanMessage(text))
    return messages


def chunk_text(chunk: Any) -> str:
    text = getattr(chunk, "text", "")
    return text if isinstance(text, str) else ""


def tool_arguments(call: dict[str, Any]) -> dict[str, Any]:
    args = call.get("args") or {}
    return args if isinstance(args, dict) else {}


def build_graph(
    *,
    run_id: str,
    user_id: int,
    roles: list[str],
    history: list[Message],
    user_content: str,
    sources: list[dict[str, Any]] | None,
):
    """按请求依赖构建状态图：router → (agent ↔ tools | generate)。"""
    settings = get_settings()
    specs = tools.available_tools(roles)
    spec_names = {spec.name: spec for spec in specs}
    read_specs = [spec for spec in specs if not spec.write]
    payload = tools.openai_tools(specs)
    read_payload = tools.openai_tools(read_specs)

    async def router_node(state: AgentState) -> dict:
        has_knowledge = bool(sources)
        try:
            decision: IntentDecision = await asyncio.wait_for(
                chat_model(settings.router_model or None)
                .with_structured_output(IntentDecision, method="function_calling")
                .ainvoke(router_input(user_content, history, specs)),
                settings.router_timeout_seconds,
            )
            intent = decision.intent
        except (asyncio.TimeoutError, APIError, ValueError, TypeError):
            intent = fallback_intent(
                user_content, history, specs, has_knowledge
            )
        if intent in BUSINESS_INTENTS and not specs:
            intent = "knowledge" if has_knowledge else "chat"
        return {"intent": intent}

    async def agent_node(state: AgentState) -> dict:
        rounds = state["rounds"]
        if state["intent"] == "mes_query" and rounds == 0 and read_payload:
            # 业务查询首轮强制走只读工具，避免模型凭历史数据作答。
            bound = chat_model().bind_tools(
                read_payload, tool_choice="required"
            )
        elif payload and rounds < settings.agent_max_tool_rounds:
            bound = chat_model().bind_tools(payload)
        else:
            bound = chat_model()
        reply = await bound.ainvoke(state["messages"])
        if (
            state["intent"] == "mes_query"
            and rounds == 0
            and read_payload
            and not reply.tool_calls
        ):
            raise llm.LLMRequestError("模型未按要求调用业务查询工具")
        calls = [
            {
                "id": call.get("id") or f"call_{uuid4().hex[:16]}",
                "name": call.get("name", ""),
                "args": tool_arguments(call),
            }
            for call in (reply.tool_calls or [])
        ]
        return {"messages": [reply], "pending_calls": calls}

    async def tool_exec_node(state: AgentState) -> dict:
        writer = get_stream_writer()
        pending = state.get("pending_calls") or []
        if not pending:
            return {"pending_calls": []}
        call = pending[0]
        rest = pending[1:]
        call_id = call["id"]
        name = call["name"]
        args = call.get("args") or {}
        rounds = state["rounds"] + (0 if rest else 1)
        spec = spec_names.get(name)

        if spec is not None and spec.write:
            # 写操作必须在执行前暂停等待人工确认；节点被恢复时会从头重放，
            # 因此 interrupt 之前不能有任何副作用。
            decision = interrupt(
                {"tool_call_id": call_id, "name": name, "args": args}
            )
            accepted = (
                isinstance(decision, dict)
                and decision.get("decision") == "accept"
            )
            if not accepted:
                summary = "用户已取消执行"
                writer(
                    {
                        "kind": "tool_result",
                        "tool_call_id": call_id,
                        "name": name,
                        "status": "rejected",
                        "summary": summary,
                        "duration_ms": 0,
                    }
                )
                return {
                    "messages": [
                        ToolMessage(
                            content=tool_message_text({"error": summary}),
                            tool_call_id=call_id,
                        )
                    ],
                    "pending_calls": rest,
                    "rounds": rounds,
                }

        writer(
            {
                "kind": "tool_call",
                "tool_call_id": call_id,
                "name": name,
                "args": args,
            }
        )
        if name in spec_names:
            execution = await tools.execute_tool(
                run_id, call_id, name, args, user_id, roles
            )
        else:
            execution = await tools.record_tool_failure(
                run_id,
                call_id,
                name,
                json.dumps(args, ensure_ascii=False),
            )
        summary = tools.summarize_result(execution.result)
        writer(
            {
                "kind": "tool_result",
                "tool_call_id": call_id,
                "name": name,
                "status": execution.status,
                "summary": summary,
                "duration_ms": execution.duration_ms,
            }
        )
        return {
            "messages": [
                ToolMessage(
                    content=tool_message_text(execution.result),
                    tool_call_id=call_id,
                )
            ],
            "pending_calls": rest,
            "rounds": rounds,
        }

    async def generate_node(state: AgentState) -> dict:
        reply = await chat_model().ainvoke(state["messages"])
        return {"messages": [reply]}

    def after_router(state: AgentState) -> str:
        if state["intent"] in BUSINESS_INTENTS and specs:
            return "agent"
        return "generate"

    def after_agent(state: AgentState) -> str:
        reply = state["messages"][-1]
        if reply.tool_calls and state["rounds"] < settings.agent_max_tool_rounds:
            return "tool_exec"
        return END

    def after_tools(state: AgentState) -> str:
        if state.get("pending_calls"):
            return "tool_exec"
        return "agent"

    builder = StateGraph(AgentState)
    builder.add_node("router", router_node)
    builder.add_node("agent", agent_node)
    builder.add_node("tool_exec", tool_exec_node)
    builder.add_node("generate", generate_node)
    builder.add_edge(START, "router")
    builder.add_conditional_edges(
        "router", after_router, {"agent": "agent", "generate": "generate"}
    )
    builder.add_conditional_edges(
        "agent", after_agent, {"tool_exec": "tool_exec", END: END}
    )
    builder.add_conditional_edges(
        "tool_exec",
        after_tools,
        {"tool_exec": "tool_exec", "agent": "agent"},
    )
    builder.add_edge("generate", END)
    return builder.compile(checkpointer=_checkpointer)


async def _stream_graph(
    graph,
    graph_input,
    *,
    run_id: str,
) -> AsyncIterator[
    llm.LLMChunk | ToolCallEvent | ToolResultEvent | ToolConfirmEvent
]:
    """统一的状态图流式循环：透传 token/工具事件，遇到 interrupt 产出确认事件。"""
    settings = get_settings()
    config = {
        "configurable": {"thread_id": run_id},
        "recursion_limit": settings.agent_max_tool_rounds * 2 + 6,
    }
    paused = False
    try:
        async for mode, payload in graph.astream(
            graph_input,
            config=config,
            stream_mode=["messages", "custom", "updates"],
        ):
            if mode == "updates":
                interrupts = (
                    payload.get("__interrupt__")
                    if isinstance(payload, dict)
                    else None
                )
                if interrupts:
                    value = getattr(interrupts[0], "value", None) or {}
                    paused = True
                    yield ToolConfirmEvent(
                        tool_call_id=str(value.get("tool_call_id", "")),
                        name=str(value.get("name", "")),
                        args=value.get("args") or {},
                    )
                continue
            if mode == "custom":
                if payload.get("kind") == "tool_call":
                    yield ToolCallEvent(
                        tool_call_id=payload["tool_call_id"],
                        name=payload["name"],
                        args=payload["args"],
                    )
                elif payload.get("kind") == "tool_result":
                    yield ToolResultEvent(
                        tool_call_id=payload["tool_call_id"],
                        name=payload["name"],
                        status=payload["status"],
                        summary=payload["summary"],
                        duration_ms=payload["duration_ms"],
                    )
                continue

            chunk, metadata = payload
            if metadata.get("langgraph_node") not in STREAM_NODES:
                continue
            text = chunk_text(chunk)
            usage = getattr(chunk, "usage_metadata", None) or {}
            event = llm.LLMChunk(
                content=text or None,
                tokens_in=usage.get("input_tokens"),
                tokens_out=usage.get("output_tokens"),
            )
            if event.content or event.tokens_in is not None:
                yield event
    except APIError as exc:
        raise llm.LLMRequestError(
            f"模型服务返回错误：{exc.__class__.__name__}"
        ) from exc
    finally:
        # 暂停等待人工确认时必须保留 checkpoint；正常结束或失败才清理。
        if not paused:
            await _release_thread(run_id)


async def stream_agent_graph(
    history: list[Message],
    user_content: str,
    sources: list[dict[str, Any]] | None,
    *,
    run_id: str,
    user_id: int,
    roles: list[str],
) -> AsyncIterator[
    llm.LLMChunk | ToolCallEvent | ToolResultEvent | ToolConfirmEvent
]:
    """流式执行状态图，产出与旧 runtime 一致的事件（写操作会暂停确认）。"""
    settings = get_settings()
    if not settings.deepseek_api_key:
        raise llm.LLMConfigError("服务端未配置 DEEPSEEK_API_KEY")
    graph = build_graph(
        run_id=run_id,
        user_id=user_id,
        roles=roles,
        history=history,
        user_content=user_content,
        sources=sources,
    )
    state = {
        "messages": initial_messages(history, user_content, sources),
        "intent": "",
        "rounds": 0,
        "pending_calls": [],
    }
    async for item in _stream_graph(graph, state, run_id=run_id):
        yield item


async def resume_agent_graph(
    *,
    run_id: str,
    user_id: int,
    roles: list[str],
    decision: str,
) -> AsyncIterator[
    llm.LLMChunk | ToolCallEvent | ToolResultEvent | ToolConfirmEvent
]:
    """恢复暂停中的状态图：decision 为 accept / reject。"""
    settings = get_settings()
    if not settings.deepseek_api_key:
        raise llm.LLMConfigError("服务端未配置 DEEPSEEK_API_KEY")
    graph = build_graph(
        run_id=run_id,
        user_id=user_id,
        roles=roles,
        history=[],
        user_content="",
        sources=None,
    )
    async for item in _stream_graph(
        graph,
        Command(resume={"decision": decision}),
        run_id=run_id,
    ):
        yield item
