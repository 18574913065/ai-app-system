from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ChatRunRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    conversation_id: int | None = Field(default=None, ge=1)
    attachment_ids: list[int] = Field(default_factory=list, max_length=10)
    regenerate: bool = False

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("内容不能为空")
        return value

    @field_validator("attachment_ids")
    @classmethod
    def attachments_not_supported_in_p1(cls, value: list[int]) -> list[int]:
        if value:
            raise ValueError("附件功能尚未开放")
        return value


class CancelData(BaseModel):
    run_id: str
    status: str = "cancelling"


class CancelResponse(BaseModel):
    success: bool = True
    data: CancelData


class ResumeRequest(BaseModel):
    decision: Literal["accept", "reject"]
