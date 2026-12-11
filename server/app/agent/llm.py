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


def _extract_chunk(payload: dict) -> LLMChunk:
    chunk = LLMChunk()
    usage = payload.get("usage")
    if usage:
        chunk.tokens_in = usage.get("prompt_tokens")
        chunk.tokens_out = usage.get("completion_tokens")
    choices = payload.get("choices") or []
    if not choices:
        return chunk
    choice = choices[0]
    delta = choice.get("delta") or {}
    chunk.content = delta.get("content")
    chunk.reasoning = delta.get("reasoning_content")
    chunk.finish_reason = choice.get("finish_reason")
    return chunk


async def stream_chat_completion(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    timeout: float | None = None,
) -> AsyncIterator[LLMChunk]:
    """调用 DeepSeek（OpenAI 兼容）流式接口，统一产出 LLMChunk。"""
    settings = get_settings()
    if not settings.deepseek_api_key:
        raise LLMConfigError("服务端未配置 DEEPSEEK_API_KEY")

    payload = {
        "model": model or settings.deepseek_chat_model,
        "messages": messages,
        "stream": True,
        "stream_options": {"include_usage": True},
        "temperature": settings.chat_temperature,
        "max_tokens": settings.chat_max_tokens,
    }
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
                    yield _extract_chunk(payload_json)
    except httpx.HTTPError as exc:
        raise LLMRequestError(
            f"无法连接模型服务：{exc.__class__.__name__}"
        ) from exc
