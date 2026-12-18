import json
import re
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

BUSINESS_TERMS = (
    "工单",
    "设备",
    "报工",
    "生产",
    "产线",
    "完工",
    "机台",
    "台账",
)
QUERY_TERMS = (
    "哪些",
    "哪个",
    "哪台",
    "多少",
    "几",
    "查询",
    "查一下",
    "查下",
    "查看",
    "看看",
    "看下",
    "列出",
    "列表",
    "有没有",
    "有什么",
    "现在",
    "当前",
    "目前",
    "最新",
    "实时",
    "状态",
    "进度",
    "负责人",
    "空闲",
    "在用",
    "维护",
    "明细",
    "记录",
    "情况",
    "汇总",
    "统计",
)
# 概念解释类问题不强制查库，例如“解释一下生产工单的状态流转”。
CONCEPT_TERMS = (
    "解释",
    "说明",
    "是什么",
    "什么是",
    "含义",
    "意思",
    "怎么理解",
    "区别",
    "流转",
    "流程",
    "状态有哪些",
    "有哪些状态",
    "为什么",
    "怎么用",
    "如何使用",
)
# 写操作指令不强制首轮只查不写，例如“新建工单”“关闭工单”。
_WRITE_VERB = r"(?<!已)(关闭|删除|指派|下达|开工|改为|改成|修改|更新|调整)(?!的)"
WRITE_PATTERNS = (
    re.compile(
        r"^(帮我|给我|请|麻烦)?\s*"
        r"(新建|创建|新增|建单|开单|建个|建一个|建立一个)"
    ),
    re.compile(
        r"(帮我|给我|请|麻烦)\s*"
        r"(新建|创建|新增|建单|开单|建个|建一个|建立一个)"
    ),
    re.compile(rf"{_WRITE_VERB}.{{0,8}}(工单|设备|报工)"),
    re.compile(rf"(工单|设备|报工).{{0,8}}{_WRITE_VERB}"),
    re.compile(r"(把|将).{0,20}(?<!已)(关闭|删除|改为|改成|指派|下达|完工|开工)"),
)
# 上一轮刚查过业务数据时，这类短追问也按业务查询处理。
FOLLOW_UP_TERMS = (
    "再查",
    "重新查",
    "再统计",
    "再算",
    "再看",
    "再来",
    "那现在",
    "现在呢",
    "当前呢",
    "还有呢",
    "还有哪些",
    "最新",
    "实时",
)


def _history_had_tool_call(history: list[Message]) -> bool:
    for message in reversed(history[-4:]):
        if message.role != "assistant":
            continue
        parts = message.parts
        if isinstance(parts, dict) and parts.get("tools"):
            return True
    return False


def needs_live_business_tool(
    text: str,
    history: list[Message],
    specs: list[tools.ToolSpec],
) -> bool:
    """判断当前问题是否属于必须实时查库的 MES 业务数据查询。"""
    if not any(not spec.write for spec in specs):
        return False
    content = text.strip()
    if not content:
        return False
    if any(term in content for term in CONCEPT_TERMS):
        return False
    if any(pattern.search(content) for pattern in WRITE_PATTERNS):
        return False
    if any(term in content for term in BUSINESS_TERMS) and any(
        term in content for term in QUERY_TERMS
    ):
        return True
    return _history_had_tool_call(history) and any(
        term in content for term in FOLLOW_UP_TERMS
    )


def first_round_tooling(
    text: str,
    history: list[Message],
    specs: list[tools.ToolSpec],
) -> tuple[list[tools.ToolSpec], str]:
    """计算首轮工具配置：业务查询强制调用只读查询工具，其余交回模型自选。"""
    if needs_live_business_tool(text, history, specs):
        read_specs = [spec for spec in specs if not spec.write]
        if read_specs:
            return read_specs, "required"
    return specs, "auto"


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


def tool_message_text(result: dict[str, Any], limit: int = 2000) -> str:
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
    first_specs, first_choice = (
        first_round_tooling(user_content, history, specs)
        if specs
        else ([], "auto")
    )

    for round_index in range(settings.agent_max_tool_rounds):
        if not tool_payload:
            break
        round_specs = first_specs if round_index == 0 else specs
        round_choice = first_choice if round_index == 0 else "auto"
        round_content: list[str] = []
        collected: dict[str, list[dict]] = {}
        async for chunk in llm.stream_chat_completion(
            messages,
            tools=tools.openai_tools(round_specs),
            tool_choice=round_choice,
        ):
            if chunk.tool_calls:
                collected["calls"] = chunk.tool_calls
            if chunk.content:
                round_content.append(chunk.content)
            yield chunk

        calls = collected.get("calls") or []
        if not calls:
            if round_choice == "required":
                raise llm.LLMRequestError("模型未按要求调用业务查询工具")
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
                    "content": tool_message_text(execution.result),
                }
            )

    async for chunk in llm.stream_chat_completion(messages):
        yield chunk
