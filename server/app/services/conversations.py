from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import utc_now
from app.models.conversation import (
    DEFAULT_CONVERSATION_TITLE,
    Conversation,
    Message,
    Run,
)


def make_title(content: str) -> str:
    title = " ".join(content.split())
    return title[:20] or DEFAULT_CONVERSATION_TITLE


async def list_conversations(
    session: AsyncSession, user_id: int, include_archived: bool = False
) -> list[Conversation]:
    statement = select(Conversation).where(Conversation.user_id == user_id)
    if not include_archived:
        statement = statement.where(Conversation.archived.is_(False))
    statement = statement.order_by(
        Conversation.updated_at.desc(), Conversation.id.desc()
    )
    result = await session.execute(statement)
    return list(result.scalars().all())


async def get_owned_conversation(
    session: AsyncSession, conversation_id: int, user_id: int
) -> Conversation | None:
    result = await session.execute(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
    )
    return result.scalar_one_or_none()


async def create_conversation(
    session: AsyncSession, user_id: int, title: str = DEFAULT_CONVERSATION_TITLE
) -> Conversation:
    conversation = Conversation(user_id=user_id, title=title)
    session.add(conversation)
    await session.flush()
    return conversation


async def delete_conversation(
    session: AsyncSession, conversation: Conversation
) -> None:
    # SQLite 默认不启用外键级联，这里显式清理关联数据。
    await session.execute(
        delete(Run).where(Run.conversation_id == conversation.id)
    )
    await session.execute(
        delete(Message).where(Message.conversation_id == conversation.id)
    )
    await session.delete(conversation)


async def list_messages(
    session: AsyncSession, conversation_id: int, limit: int = 200
) -> list[Message]:
    result = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(limit)
    )
    return list(reversed(result.scalars().all()))


async def recent_history(
    session: AsyncSession, conversation_id: int, limit: int = 40
) -> list[Message]:
    result = await session.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.status.in_(("complete", "cancelled")),
            Message.content != "",
        )
        .order_by(Message.id.desc())
        .limit(limit)
    )
    return list(reversed(result.scalars().all()))


async def last_user_message(
    session: AsyncSession, conversation_id: int
) -> Message | None:
    result = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.role == "user")
        .order_by(Message.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def touch_conversation(conversation: Conversation) -> None:
    conversation.updated_at = utc_now()
