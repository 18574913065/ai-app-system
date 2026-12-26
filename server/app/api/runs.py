import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import graph as agent_graph
from app.core.config import get_settings
from app.core.deps import ChatUser
from app.services.system import effective_permissions
from app.core.rate_limit import ai_rate_limiter
from app.core.security import utc_now
from app.db.session import SessionLocal
from app.knowledge.retrieval import build_search_query
from app.knowledge.search import search_knowledge
from app.models.conversation import (
    DEFAULT_CONVERSATION_TITLE,
    Conversation,
    Message,
    Run,
)
from app.schemas.runs import (
    CancelData,
    CancelResponse,
    ChatRunRequest,
    ResumeRequest,
)
from app.services import conversations as conversation_service
from app.services.runs import RunHandle, run_registry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ai", tags=["AI 对话"])

ERROR_CODES = {
    agent_graph.LLMConfigError: ("LLM_NOT_CONFIGURED", "服务端未配置 DEEPSEEK_API_KEY"),
    agent_graph.LLMRequestError: ("LLM_REQUEST_FAILED", "模型服务暂时不可用，请稍后重试"),
    TimeoutError: ("RUN_TIMEOUT", "生成超时，请重试"),
}


CITATION_PATTERN = re.compile(r"\[(\d+)\]")


def sanitize_citations(
    content: str, sources: list[dict[str, Any]]
) -> str:
    """删掉回答中不存在的引用编号，避免模型沿用历史编号或凭空编号。"""
    count = len(sources)

    def replace(match: re.Match[str]) -> str:
        number = int(match.group(1))
        return match.group(0) if 1 <= number <= count else ""

    return CITATION_PATTERN.sub(replace, content)


def used_sources(
    content: str, sources: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """只返回回答里实际引用了的 [n] 来源，并保留原引用编号。"""
    cited = sorted({int(match) for match in CITATION_PATTERN.findall(content)})
    if not cited:
        return []
    used: list[dict[str, Any]] = []
    for number in cited:
        if 1 <= number <= len(sources):
            item = dict(sources[number - 1])
            item["ref_index"] = number
            used.append(item)
    return used


def format_sse(event: str, data: dict, event_id: int) -> str:
    serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"id: {event_id}\nevent: {event}\ndata: {serialized}\n\n"


def error_payload(exc: BaseException) -> tuple[str, str]:
    for exc_type, payload in ERROR_CODES.items():
        if isinstance(exc, exc_type):
            return payload
    return "LLM_FAILED", "生成失败，请稍后重试"


async def prepare_run(
    session: AsyncSession, user_id: int, payload: ChatRunRequest
) -> tuple[Conversation, Message, Message, Run, list[Message], str]:
    if payload.conversation_id is not None:
        conversation = await conversation_service.get_owned_conversation(
            session, payload.conversation_id, user_id
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="会话不存在")
        if conversation.archived:
            raise HTTPException(status_code=409, detail="会话已归档，无法继续对话")
    else:
        conversation = await conversation_service.create_conversation(
            session, user_id
        )

    history = await conversation_service.recent_history(session, conversation.id)

    settings = get_settings()
    run_id = uuid4().hex
    if payload.regenerate:
        last_user = await conversation_service.last_user_message(
            session, conversation.id
        )
        if last_user is None:
            raise HTTPException(status_code=400, detail="没有可重新生成的消息")
        content = last_user.content
        history = [message for message in history if message.id < last_user.id]
        # 重新生成时删除该用户消息之后的旧回答，避免历史里出现多份回答。
        await session.execute(
            delete(Message).where(
                Message.conversation_id == conversation.id,
                Message.id > last_user.id,
            )
        )
        user_message = last_user
    else:
        content = payload.content
        user_message = Message(
            conversation_id=conversation.id,
            role="user",
            content=payload.content,
            status="complete",
        )
        session.add(user_message)
    assistant_message = Message(
        conversation_id=conversation.id,
        role="assistant",
        content="",
        status="streaming",
    )
    run = Run(
        id=run_id,
        conversation_id=conversation.id,
        user_id=user_id,
        status="running",
        model=settings.deepseek_chat_model,
        started_at=utc_now(),
    )
    session.add_all([user_message, assistant_message, run])
    if conversation.title == DEFAULT_CONVERSATION_TITLE and not history:
        conversation.title = conversation_service.make_title(content)
    conversation_service.touch_conversation(conversation)
    await session.commit()
    return conversation, user_message, assistant_message, run, history, content


async def persist_run(
    run_id: str,
    assistant_message_id: int,
    content: str,
    status: str,
    finish_reason: str | None,
    error: str | None,
    tokens_in: int,
    tokens_out: int,
    sources: list[dict[str, Any]] | None = None,
    tool_parts: list[dict[str, Any]] | None = None,
    pause: dict[str, Any] | None = None,
) -> None:
    try:
        async with SessionLocal() as session:
            run = await session.get(Run, run_id)
            message = await session.get(Message, assistant_message_id)
            if message is not None:
                message.content = content
                message.status = "complete" if status == "completed" else status
                parts: dict[str, Any] = {}
                if sources:
                    parts["sources"] = sources
                if tool_parts:
                    parts["tools"] = tool_parts
                if pause:
                    parts["pause"] = pause
                message.parts = parts or None
            if run is not None:
                run.status = status
                run.finish_reason = finish_reason
                run.error = error
                run.tokens_in = tokens_in
                run.tokens_out = tokens_out
                run.finished_at = utc_now() if status != "paused" else None
                conversation = await session.get(Conversation, run.conversation_id)
                if conversation is not None:
                    conversation.updated_at = utc_now()
            await session.commit()
    except Exception:
        logger.exception("保存运行结果失败", extra={"run_id": run_id})


SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def make_producer(
    stream: AsyncIterator[Any],
    *,
    queue: asyncio.Queue[tuple[str, Any]],
    timeout_seconds: float,
):
    async def produce() -> None:
        try:
            async with asyncio.timeout(timeout_seconds):
                async for item in stream:
                    if isinstance(item, agent_graph.LLMChunk):
                        await queue.put(("chunk", item))
                    elif isinstance(item, agent_graph.ToolCallEvent):
                        await queue.put(("tool_call", item))
                    elif isinstance(item, agent_graph.ToolConfirmEvent):
                        await queue.put(("tool_confirm", item))
                    else:
                        await queue.put(("tool_result", item))
            await queue.put(("done", None))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await queue.put(("error", exc))

    return asyncio.create_task(produce())


async def stream_sse(
    *,
    request: Request,
    handle: RunHandle,
    run_id: str,
    conversation_id: int,
    conversation_title: str,
    assistant_message_id: int,
    sources: list[dict[str, Any]],
    queue: asyncio.Queue[tuple[str, Any]],
    producer: asyncio.Task,
    initial_content: str = "",
    initial_tools: list[dict[str, Any]] | None = None,
    initial_tokens_in: int = 0,
    initial_tokens_out: int = 0,
) -> AsyncIterator[str]:
    settings = get_settings()
    event_id = 0
    content_parts: list[str] = [initial_content] if initial_content else []
    tool_parts: list[dict[str, Any]] = [
        dict(part) for part in (initial_tools or [])
    ]
    tokens_in = initial_tokens_in
    tokens_out = initial_tokens_out
    finish_reason: str | None = None
    status = "completed"
    error_message: str | None = None
    pause_payload: dict[str, Any] | None = None
    last_heartbeat = time.monotonic()

    def sse(event: str, data: dict) -> str:
        nonlocal event_id
        event_id += 1
        return format_sse(event, data, event_id)

    yield sse(
        "run.started",
        {
            "run_id": run_id,
            "conversation_id": conversation_id,
            "message_id": assistant_message_id,
            "conversation_title": conversation_title,
        },
    )

    final_sources: list[dict[str, Any]] = []
    try:
        while True:
            if await request.is_disconnected():
                status, finish_reason = "cancelled", "cancelled"
                break

            get_task = asyncio.create_task(queue.get())
            cancel_task = asyncio.create_task(handle.cancelled.wait())
            done, pending = await asyncio.wait(
                {get_task, cancel_task},
                timeout=settings.sse_heartbeat_seconds,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

            if cancel_task in done and cancel_task.result():
                status, finish_reason = "cancelled", "cancelled"
                break
            if get_task not in done:
                if (
                    time.monotonic() - last_heartbeat
                    >= settings.sse_heartbeat_seconds
                ):
                    last_heartbeat = time.monotonic()
                    yield ": heartbeat\n\n"
                continue

            kind, value = get_task.result()
            if kind == "chunk":
                chunk: agent_graph.LLMChunk = value
                if chunk.reasoning:
                    yield sse("reasoning.delta", {"delta": chunk.reasoning})
                if chunk.content:
                    content_parts.append(chunk.content)
                    last_heartbeat = time.monotonic()
                    yield sse("message.delta", {"delta": chunk.content})
                if chunk.finish_reason:
                    finish_reason = chunk.finish_reason
                if chunk.tokens_in is not None or chunk.tokens_out is not None:
                    tokens_in = chunk.tokens_in or tokens_in
                    tokens_out = chunk.tokens_out or tokens_out
                    yield sse(
                        "usage",
                        {"tokens_in": tokens_in, "tokens_out": tokens_out},
                    )
            elif kind == "tool_call":
                event: agent_graph.ToolCallEvent = value
                last_heartbeat = time.monotonic()
                existing = next(
                    (
                        part
                        for part in tool_parts
                        if part["tool_call_id"] == event.tool_call_id
                    ),
                    None,
                )
                if existing is None:
                    tool_parts.append(
                        {
                            "tool_call_id": event.tool_call_id,
                            "name": event.name,
                            "args": event.args,
                            "status": "running",
                        }
                    )
                else:
                    existing.update(
                        {
                            "name": event.name,
                            "args": event.args,
                            "status": "running",
                        }
                    )
                yield sse(
                    "tool.call",
                    {
                        "tool_call_id": event.tool_call_id,
                        "name": event.name,
                        "args": event.args,
                    },
                )
            elif kind == "tool_result":
                event: agent_graph.ToolResultEvent = value
                last_heartbeat = time.monotonic()
                for part in tool_parts:
                    if part["tool_call_id"] == event.tool_call_id:
                        part.update(
                            {
                                "status": event.status,
                                "summary": event.summary,
                                "duration_ms": event.duration_ms,
                            }
                        )
                        break
                yield sse(
                    "tool.result",
                    {
                        "tool_call_id": event.tool_call_id,
                        "status": event.status,
                        "summary": event.summary,
                        "duration_ms": event.duration_ms,
                    },
                )
            elif kind == "tool_confirm":
                event: agent_graph.ToolConfirmEvent = value
                last_heartbeat = time.monotonic()
                existing = next(
                    (
                        part
                        for part in tool_parts
                        if part["tool_call_id"] == event.tool_call_id
                    ),
                    None,
                )
                if existing is None:
                    tool_parts.append(
                        {
                            "tool_call_id": event.tool_call_id,
                            "name": event.name,
                            "args": event.args,
                            "status": "pending",
                        }
                    )
                else:
                    existing.update(
                        {
                            "name": event.name,
                            "args": event.args,
                            "status": "pending",
                        }
                    )
                pause_payload = {
                    "run_id": run_id,
                    "tool_call_id": event.tool_call_id,
                }
                status, finish_reason = "paused", "awaiting_confirmation"
                yield sse(
                    "run.paused",
                    {
                        "run_id": run_id,
                        "conversation_id": conversation_id,
                        "message_id": assistant_message_id,
                        "tool_call_id": event.tool_call_id,
                        "name": event.name,
                        "args": event.args,
                    },
                )
                break
            elif kind == "done":
                finish_reason = finish_reason or "stop"
                break
            else:
                exc: BaseException = value
                code, message = error_payload(exc)
                status, finish_reason = "error", "error"
                error_message = f"{code}: {message}"
                if not isinstance(exc, (agent_graph.LLMConfigError, TimeoutError)):
                    logger.exception("生成失败", exc_info=exc)
                yield sse("run.error", {"code": code, "message": message})
                break
    finally:
        producer.cancel()
        await asyncio.gather(producer, return_exceptions=True)
        await run_registry.remove(run_id)
        final_content = sanitize_citations("".join(content_parts), sources)
        final_sources = used_sources(final_content, sources)
        await persist_run(
            run_id=run_id,
            assistant_message_id=assistant_message_id,
            content=final_content,
            status=status,
            finish_reason=finish_reason,
            error=error_message,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            sources=final_sources,
            tool_parts=tool_parts,
            pause=pause_payload,
        )

    if status == "paused":
        return
    if final_sources:
        yield sse("citation", {"sources": final_sources})
    if status != "error":
        yield sse("run.completed", {"finish_reason": finish_reason or "stop"})


@router.post("/runs/stream")
async def stream_run(
    payload: ChatRunRequest,
    request: Request,
    user: ChatUser,
    _: None = Depends(ai_rate_limiter),
):
    settings = get_settings()
    # 流式响应生命周期较长，准备阶段单独使用会话，避免长期占用连接。
    async with SessionLocal() as session:
        conversation, _, assistant_message, run, history, content = await prepare_run(
            session, user.id, payload
        )
        user_permissions = await effective_permissions(session, user)
    run_id = run.id
    assistant_message_id = assistant_message.id
    sources: list[dict[str, Any]] = []
    try:
        async with SessionLocal() as session:
            sources = await search_knowledge(
                session, build_search_query(content, history)
            )
    except Exception:
        logger.exception("知识库检索失败", extra={"run_id": run_id})
    handle = await run_registry.register(run_id, user.id)
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=256)
    producer = make_producer(
        agent_graph.stream_agent_graph(
            history,
            content,
            sources,
            run_id=run_id,
            user_id=user.id,
            permissions=user_permissions,
        ),
        queue=queue,
        timeout_seconds=settings.run_timeout_seconds,
    )
    return StreamingResponse(
        stream_sse(
            request=request,
            handle=handle,
            run_id=run_id,
            conversation_id=conversation.id,
            conversation_title=conversation.title,
            assistant_message_id=assistant_message_id,
            sources=sources,
            queue=queue,
            producer=producer,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.post("/runs/{run_id}/resume")
async def resume_run(
    run_id: str,
    payload: ResumeRequest,
    request: Request,
    user: ChatUser,
    _: None = Depends(ai_rate_limiter),
):
    settings = get_settings()
    async with SessionLocal() as session:
        run = await session.get(Run, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="运行不存在或已结束")
        if run.user_id != user.id:
            raise HTTPException(status_code=403, detail="只能操作本人的运行")
        if run.status != "paused":
            raise HTTPException(status_code=409, detail="当前运行没有待确认操作")
        message_result = await session.execute(
            select(Message)
            .where(
                Message.conversation_id == run.conversation_id,
                Message.role == "assistant",
                Message.status == "paused",
            )
            .order_by(Message.id.desc())
            .limit(1)
        )
        assistant_message = message_result.scalar_one_or_none()
        if assistant_message is None:
            raise HTTPException(status_code=409, detail="待确认消息不存在")
        conversation = await session.get(Conversation, run.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=409, detail="会话不存在")
    if not await agent_graph.has_checkpoint(run_id):
        raise HTTPException(status_code=409, detail="待确认操作已失效，请重新发起")

    initial_content = assistant_message.content or ""
    initial_tools = list((assistant_message.parts or {}).get("tools") or [])
    initial_tokens_in = run.tokens_in or 0
    initial_tokens_out = run.tokens_out or 0
    async with SessionLocal() as session:
        run_row = await session.get(Run, run_id)
        message_row = await session.get(Message, assistant_message.id)
        if run_row is not None:
            run_row.status = "running"
            run_row.finish_reason = None
        if message_row is not None:
            message_row.status = "streaming"
        await session.commit()
        user_permissions = await effective_permissions(session, user)

    handle = await run_registry.register(run_id, user.id)
    queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue(maxsize=256)
    producer = make_producer(
        agent_graph.resume_agent_graph(
            run_id=run_id,
            user_id=user.id,
            permissions=user_permissions,
            decision=payload.decision,
        ),
        queue=queue,
        timeout_seconds=settings.run_timeout_seconds,
    )
    return StreamingResponse(
        stream_sse(
            request=request,
            handle=handle,
            run_id=run_id,
            conversation_id=conversation.id,
            conversation_title=conversation.title,
            assistant_message_id=assistant_message.id,
            sources=[],
            queue=queue,
            producer=producer,
            initial_content=initial_content,
            initial_tools=initial_tools,
            initial_tokens_in=initial_tokens_in,
            initial_tokens_out=initial_tokens_out,
        ),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.post("/runs/{run_id}/cancel", response_model=CancelResponse)
async def cancel_run(
    run_id: str,
    user: ChatUser,
    _: None = Depends(ai_rate_limiter),
):
    result = await run_registry.cancel(run_id, user.id)
    if result == "not_found":
        raise HTTPException(status_code=404, detail="运行不存在或已结束")
    if result == "forbidden":
        raise HTTPException(status_code=403, detail="只能取消本人的运行")
    return CancelResponse(data=CancelData(run_id=run_id))