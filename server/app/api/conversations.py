from fastapi import APIRouter, HTTPException

from app.core.deps import CurrentUser, DbSession
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationListResponse,
    ConversationOut,
    ConversationResponse,
    ConversationUpdateRequest,
    DeleteResponse,
    MessageListResponse,
)
from app.services import conversations as conversation_service

router = APIRouter(prefix="/api/ai/conversations", tags=["AI 会话"])


async def get_conversation_or_404(
    session, conversation_id: int, user_id: int
):
    conversation = await conversation_service.get_owned_conversation(
        session, conversation_id, user_id
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="会话不存在")
    return conversation


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    user: CurrentUser, session: DbSession, include_archived: bool = False
):
    items = await conversation_service.list_conversations(
        session, user.id, include_archived=include_archived
    )
    return ConversationListResponse(data=items)


@router.post("", response_model=ConversationResponse)
async def create_conversation(
    payload: ConversationCreateRequest, user: CurrentUser, session: DbSession
):
    conversation = await conversation_service.create_conversation(
        session, user.id, title=payload.title.strip()
    )
    await session.commit()
    return ConversationResponse(data=ConversationOut.model_validate(conversation))


@router.patch("/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: int,
    payload: ConversationUpdateRequest,
    user: CurrentUser,
    session: DbSession,
):
    conversation = await get_conversation_or_404(session, conversation_id, user.id)
    if payload.title is not None:
        conversation.title = payload.title
    if payload.archived is not None:
        conversation.archived = payload.archived
    conversation_service.touch_conversation(conversation)
    await session.commit()
    return ConversationResponse(data=ConversationOut.model_validate(conversation))


@router.delete("/{conversation_id}", response_model=DeleteResponse)
async def delete_conversation(
    conversation_id: int, user: CurrentUser, session: DbSession
):
    conversation = await get_conversation_or_404(session, conversation_id, user.id)
    await conversation_service.delete_conversation(session, conversation)
    await session.commit()
    return DeleteResponse(data={"id": conversation_id})


@router.get("/{conversation_id}/messages", response_model=MessageListResponse)
async def list_messages(
    conversation_id: int, user: CurrentUser, session: DbSession
):
    await get_conversation_or_404(session, conversation_id, user.id)
    messages = await conversation_service.list_messages(session, conversation_id)
    return MessageListResponse(data=messages)
