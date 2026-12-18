import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["DB_AUTO_CREATE"] = "true"
os.environ["JWT_SECRET"] = "test-secret-that-is-long-enough-for-p0-tests"
os.environ["ADMIN_PASSWORD"] = "test-admin-password"
os.environ["COMMON_PASSWORD"] = "test-common-password"
os.environ["SSE_ECHO_INTERVAL_MS"] = "5"
os.environ["SSE_HEARTBEAT_SECONDS"] = "0.02"
os.environ["DEEPSEEK_API_KEY"] = "test-key"

from app.agent import graph as agent_graph  # noqa: E402
from app.agent import llm  # noqa: E402
from app.core.rate_limit import ai_rate_limiter, login_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def engine() -> str:
    """当前测试运行的智能体引擎：由 AGENT_ENGINE 环境变量决定。"""
    return os.environ.get("AGENT_ENGINE", "graph")


@pytest_asyncio.fixture(autouse=True)
async def reset_rate_limiters() -> AsyncIterator[None]:
    login_rate_limiter._hits.clear()
    ai_rate_limiter._hits.clear()
    yield
    login_rate_limiter._hits.clear()
    ai_rate_limiter._hits.clear()


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as test_client:
            yield test_client


def has_tool_message(messages: list[Any]) -> bool:
    for message in messages:
        if isinstance(message, dict):
            if message.get("role") == "tool":
                return True
        elif getattr(message, "type", None) == "tool":
            return True
    return False


class FakeChatModel(BaseChatModel):
    """两套引擎共用的假模型：旧链路走流式函数，新链路走 LangGraph 聊天模型。"""

    pieces: tuple[str, ...] = ()
    usage: tuple[int, int] | None = None
    delay: float = 0.0
    error: bool = False
    intent: str = "chat"
    tool_calls: list[dict[str, Any]] | None = None
    check: Callable[[list[Any]], None] | None = None
    received: list[Any] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _want_tool_calls(self, messages: list[Any]) -> bool:
        return bool(self.tool_calls) and not has_tool_message(messages)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.received.append(messages)
        if self.check:
            self.check(messages)
        if self.error:
            raise llm.LLMConfigError("未配置")
        if self._want_tool_calls(messages):
            return ChatResult(
                generations=[
                    ChatGeneration(
                        message=AIMessage(content="", tool_calls=self.tool_calls)
                    )
                ]
            )
        return ChatResult(
            generations=[
                ChatGeneration(message=AIMessage(content="".join(self.pieces)))
            ]
        )

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        self.received.append(messages)
        if self.check:
            self.check(messages)
        if self.error:
            raise llm.LLMConfigError("未配置")
        if self._want_tool_calls(messages):
            yield ChatGenerationChunk(
                message=AIMessageChunk(content="", tool_calls=self.tool_calls)
            )
            return
        for index, piece in enumerate(self.pieces):
            if self.delay:
                await asyncio.sleep(self.delay)
            meta: dict[str, Any] = {}
            if index == len(self.pieces) - 1 and self.usage:
                meta["usage_metadata"] = {
                    "input_tokens": self.usage[0],
                    "output_tokens": self.usage[1],
                    "total_tokens": sum(self.usage),
                }
            yield ChatGenerationChunk(
                message=AIMessageChunk(content=piece, **meta)
            )

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        intent = self.intent

        class _Structured:
            async def ainvoke(self, messages, config=None):
                return schema(intent=intent)

        return _Structured()


def message_contents(messages: list[Any]) -> list[str]:
    return [
        message["content"] if isinstance(message, dict) else message.content
        for message in messages
    ]


def use_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    pieces: tuple[str, ...],
    *,
    usage: tuple[int, int] | None = None,
    delay: float = 0.0,
    error: bool = False,
    intent: str = "chat",
    tool_calls: list[dict[str, Any]] | None = None,
    check: Callable[[list[Any]], None] | None = None,
) -> FakeChatModel:
    """同时替换旧链路流式函数与 LangGraph 模型，保证两套引擎测试行为一致。"""
    model = FakeChatModel(
        pieces=pieces,
        usage=usage,
        delay=delay,
        error=error,
        intent=intent,
        tool_calls=tool_calls,
        check=check,
    )

    async def stream(messages, **kwargs):
        if check:
            check(messages)
        if error:
            raise llm.LLMConfigError("未配置")
        if tool_calls and not has_tool_message(messages):
            yield llm.LLMChunk(
                finish_reason="tool_calls",
                tool_calls=[
                    {
                        "id": call["id"],
                        "name": call["name"],
                        "arguments": json.dumps(
                            call.get("args") or {}, ensure_ascii=False
                        ),
                    }
                    for call in tool_calls
                ],
            )
            return
        for piece in pieces:
            if delay:
                await asyncio.sleep(delay)
            yield llm.LLMChunk(content=piece)
        if usage:
            yield llm.LLMChunk(
                finish_reason="stop", tokens_in=usage[0], tokens_out=usage[1]
            )
        else:
            yield llm.LLMChunk(finish_reason="stop")

    monkeypatch.setattr(llm, "stream_chat_completion", stream)
    monkeypatch.setattr(agent_graph, "chat_model", lambda _model=None: model)
    return model


async def login(client: AsyncClient, username: str = "admin") -> dict:
    password = (
        "test-admin-password" if username == "admin" else "test-common-password"
    )
    response = await client.post(
        "/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    return response.json()["data"]


def auth_headers(token_data: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_data['accessToken']}"}
