from collections.abc import AsyncIterator
from typing import Any

from app.agent import llm
from app.agent.prompts import SYSTEM_PROMPT
from app.core.config import get_settings
from app.models.conversation import Message

KNOWLEDGE_INSTRUCTION = """以下是从内部知识库检索到的资料。回答时优先依据这些资料，并用 [1][2] 这样的编号标注引用来源；资料不足以回答时，明确说明「知识库中没有找到」，不要编造。不要复述这段说明。"""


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


async def stream_chat(
    messages: list[dict[str, str]],
) -> AsyncIterator[llm.LLMChunk]:
    """P1/P2 单 Agent 流式回复；P3 会在这里加入工具调用循环。"""
    async for chunk in llm.stream_chat_completion(messages):
        yield chunk
