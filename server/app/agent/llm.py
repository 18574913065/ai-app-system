import json
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx

from app.core.config import get_settings


class LLMConfigError(RuntimeError):
    """模型未配置，例如缺少 API Key。"""


class LLMRequestError(RuntimeError):
    """模型服务返回错误。"""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class LLMChunk:
    content: str | None = None
    reasoning: str | None = None
    finish_reason: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    tool_calls: list[dict] | None = None


def _extract_chunk(payload: dict) -> tuple[LLMChunk, list[dict]]:
    chunk = LLMChunk()
    usage = payload.get("usage")
    if usage:
        chunk.tokens_in = usage.get("prompt_tokens")
        chunk.tokens_out = usage.get("completion_tokens")
    choices = payload.get("choices") or []
    if not choices:
        return chunk, []
    choice = choices[0]
    delta = choice.get("delta") or {}
    chunk.content = delta.get("content")
    chunk.reasoning = delta.get("reasoning_content")
    chunk.finish_reason = choice.get("finish_reason")
    return chunk, delta.get("tool_calls") or []


def build_chat_payload(
    messages: list[dict],
    *,
    model: str | None = None,
    tools: list[dict] | None = None,
    tool_choice: str | dict = "auto",
) -> dict:
    settings = get_settings()
    payload: dict = {
        "model": model or settings.deepseek_chat_model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": settings.chat_temperature,
        "max_tokens": settings.chat_max_tokens,
        # deepseek-flash 默认开启思考模式：思考模式下不支持 tool_choice=required，
        # 且多轮工具调用必须回传 reasoning_content，这里固定使用非思考模式。
        "thinking": {"type": "disabled"},
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = tool_choice or "auto"
    return payload


async def stream_chat_completion(
    messages: list[dict],
    *,
    model: str | None = None,
    timeout: float | None = None,
    tools: list[dict] | None = None,
    tool_choice: str | dict = "auto",
) -> AsyncIterator[LLMChunk]:
    """调用 DeepSeek（OpenAI 兼容）流式接口，统一产出 LLMChunk。"""
    settings = get_settings()
    if not settings.deepseek_api_key:
        raise LLMConfigError("服务端未配置 DEEPSEEK_API_KEY")

    payload = build_chat_payload(
        messages, model=model, tools=tools, tool_choice=tool_choice
    )
    url = f"{settings.deepseek_base_url.rstrip('/')}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.deepseek_api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    read_timeout = timeout or settings.run_timeout_seconds

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(read_timeout, connect=10.0),
            trust_env=settings.deepseek_trust_env,
        ) as client:
            async with client.stream(
                "POST", url, json=payload, headers=headers
            ) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode(
                        "utf-8", errors="replace"
                    )
                    raise LLMRequestError(
                        f"模型服务返回 {response.status_code}: {body[:300]}",
                        status_code=response.status_code,
                    )
                tool_calls: dict[int, dict] = {}
                emitted_tool_calls = False
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data = line.removeprefix("data:").strip()
                    if data == "[DONE]":
                        break
                    try:
                        payload_json = json.loads(data)
                    except ValueError:
                        continue
                    chunk, raw_tool_calls = _extract_chunk(payload_json)
                    for item in raw_tool_calls:
                        index = item.get("index", 0)
                        entry = tool_calls.setdefault(
                            index,
                            {"id": "", "name": "", "arguments": ""},
                        )
                        if item.get("id"):
                            entry["id"] = item["id"]
                        function = item.get("function") or {}
                        if function.get("name"):
                            entry["name"] = function["name"]
                        if function.get("arguments"):
                            entry["arguments"] += function["arguments"]
                    if chunk.finish_reason == "tool_calls" and tool_calls:
                        chunk.tool_calls = [
                            tool_calls[index]
                            for index in sorted(tool_calls)
                        ]
                        emitted_tool_calls = True
                    yield chunk
                if tool_calls and not emitted_tool_calls:
                    yield LLMChunk(
                        finish_reason="tool_calls",
                        tool_calls=[tool_calls[index] for index in sorted(tool_calls)],
                    )
    except httpx.HTTPError as exc:
        raise LLMRequestError(
            f"无法连接模型服务：{exc.__class__.__name__}"
        ) from exc
