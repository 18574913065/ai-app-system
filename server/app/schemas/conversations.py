from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    archived: bool
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    status: str
    parts: dict | None = None
    created_at: datetime


class ConversationListResponse(BaseModel):
    success: bool = True
    data: list[ConversationOut]


class ConversationResponse(BaseModel):
    success: bool = True
    data: ConversationOut


class MessageListResponse(BaseModel):
    success: bool = True
    data: list[MessageOut]


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="新会话", min_length=1, max_length=120)


class ConversationUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    archived: bool | None = None

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("会话标题不能为空")
        return value.strip() if value is not None else None


class DeleteResponse(BaseModel):
    success: bool = True
    data: dict
