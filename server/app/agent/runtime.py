from collections.abc import AsyncIterator

from app.agent import llm
from app.agent.prompts import SYSTEM_PROMPT
from app.core.config import get_settings
from app.models.conversation import Message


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


def build_messages(
    history: list[Message], user_content: str
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        *trim_history(history),
        {"role": "user", "content": user_content},
    ]


async def stream_chat(
    messages: list[dict[str, str]],
) -> AsyncIterator[llm.LLMChunk]:
    """P1 单 Agent 流式回复；P3 会在这里加入工具调用循环。"""
    async for chunk in llm.stream_chat_completion(messages):
        yield chunk
