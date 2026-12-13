import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.agent import llm, tools
from app.agent.prompts import SYSTEM_PROMPT
from app.core.config import get_settings
from app.models.conversation import Message

KNOWLEDGE_INSTRUCTION = """以下是从内部知识库检索到的资料，仅用于通用知识问答，用 [1][2] 这样的编号标注引用来源。
重要：涉及工单、设备、报工等 MES 业务数据的查询，必须调用对应业务工具获取实时数据，不要依据本资料回答，也不要因为本资料找不到就回答无法查询。不要复述这段说明。"""


def trim_history(messages: list[Message]) -> list[dict[str, str]]:
    """保留最近 N 轮、总字符数受限的对话历史，避免上下文无限增长。"""
    settings = get_settings()
    selected = messages[-settings.history_max_turns * 2 :]
    kept: list[dict[str, str]] = []
    total_chars = 0
    for message in reversed(selected):
        if kept and total_chars + len(message.content) > settings.history_max_chars:
            break
        kept.append({"role": message.role, "content": message.content})
        total_chars += len(message.content)
    kept.reverse()
    return kept


def format_sources(sources: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for index, source in enumerate(sources, start=1):
        page = f"第 {source['page']} 页" if source.get("page") else "无页码"
        blocks.append(
            f"[{index}] 文件：{source['filename']}（{page}）\n{source['snippet']}"
        )
    return "\n\n".join(blocks)


def build_messages(
    history: list[Message],
    user_content: str,
    sources: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT}
    ]
    if sources:
        messages.append(
            {
                "role": "system",
                "content": f"{KNOWLEDGE_INSTRUCTION}\n\n{format_sources(sources)}",
            }
        )
    messages.extend(trim_history(history))
    messages.append({"role": "user", "content": user_content})
    return messages


@dataclass
class ToolCallEvent:
    tool_call_id: str
    name: str
    args: dict[str, Any]


@dataclass
class ToolResultEvent:
    tool_call_id: str
    name: str
    status: str
    summary: str
    duration_ms: int


def _tool_message(result: dict[str, Any], limit: int = 2000) -> str:
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}…"


async def stream_agent(
    history: list[Message],
    user_content: str,
    sources: list[dict[str, Any]] | None,
    *,
    run_id: str,
    user_id: int,
    roles: list[str],
) -> AsyncIterator[llm.LLMChunk | ToolCallEvent | ToolResultEvent]:
    """带工具调用循环的 Agent 流式回复，最多 N 轮工具调用。"""
    settings = get_settings()
    messages: list[dict] = build_messages(history, user_content, sources)
    specs = tools.available_tools(roles)
    tool_payload = tools.openai_tools(specs) if specs else None

    for _ in range(settings.agent_max_tool_rounds):
        if not tool_payload:
            break
        round_content: list[str] = []
        collected: dict[str, list[dict]] = {}
        async for chunk in llm.stream_chat_completion(
            messages, tools=tool_payload
        ):
            if chunk.tool_calls:
                collected["calls"] = chunk.tool_calls
            if chunk.content:
                round_content.append(chunk.content)
            yield chunk

        calls = collected.get("calls") or []
        if not calls:
            return

        assistant_calls: list[dict] = []
        for call in calls:
            call_id = call.get("id") or f"call_{uuid4().hex[:16]}"
            assistant_calls.append(
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": call.get("name", ""),
                        "arguments": call.get("arguments") or "{}",
                    },
                }
            )
        messages.append(
            {
                "role": "assistant",
                "content": "".join(round_content),
                "tool_calls": assistant_calls,
            }
        )

        for call, assistant_call in zip(calls, assistant_calls):
            call_id = assistant_call["id"]
            name = assistant_call["function"]["name"]
            raw_args = assistant_call["function"]["arguments"]
            try:
                parsed_args = json.loads(raw_args)
                if not isinstance(parsed_args, dict):
                    raise ValueError
            except ValueError:
                yield ToolCallEvent(
                    tool_call_id=call_id, name=name, args={}
                )
                execution = await tools.record_tool_failure(
                    run_id, call_id, name, raw_args
                )
                parsed_args = {}
            else:
                yield ToolCallEvent(
                    tool_call_id=call_id, name=name, args=parsed_args
                )
                execution = await tools.execute_tool(
                    run_id,
                    call_id,
                    name,
                    parsed_args,
                    user_id,
                    roles,
                )

            summary = tools.summarize_result(execution.result)
            yield ToolResultEvent(
                tool_call_id=call_id,
                name=name,
                status=execution.status,
                summary=summary,
                duration_ms=execution.duration_ms,
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": _tool_message(execution.result),
                }
            )

    async for chunk in llm.stream_chat_completion(messages):
        yield chunk
