from datetime import datetime

from pydantic import BaseModel, ConfigDict


class KnowledgeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    mime: str
    size: int
    status: str
    error: str | None
    created_at: datetime
    updated_at: datetime


class KnowledgeDocumentListResponse(BaseModel):
    success: bool = True
    data: list[KnowledgeDocumentOut]
    total: int
    ready: int
    processing: int


class KnowledgeDocumentResponse(BaseModel):
    success: bool = True
    data: KnowledgeDocumentOut


class KnowledgeDeleteResponse(BaseModel):
    success: bool = True
    data: dict
