import logging
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import DbSession, KnowledgeManager, KnowledgeViewer
from app.knowledge.constants import (
    ALLOWED_SUFFIXES,
    PROCESSING_STATUSES,
    STATUS_PENDING,
    STATUS_READY,
    SUFFIX_MIME,
)
from app.knowledge.ingest import process_document
from app.models.knowledge import (
    DOCUMENT_STATUSES,
    KnowledgeChunk,
    KnowledgeDocument,
)
from app.schemas.knowledge import (
    KnowledgeDeleteResponse,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ai/knowledge", tags=["AI 知识库"])


async def get_document_or_404(
    session: AsyncSession, document_id: int
) -> KnowledgeDocument:
    document = await session.get(KnowledgeDocument, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return document


def escape_like(value: str) -> str:
    """转义 LIKE 通配符，避免用户输入被当成模式。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/documents", response_model=KnowledgeDocumentListResponse)
async def list_documents(
    _: KnowledgeViewer,
    session: DbSession,
    keyword: str | None = Query(default=None, max_length=200),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
):
    if status and status != "processing" and status not in DOCUMENT_STATUSES:
        raise HTTPException(status_code=400, detail="不支持的状态筛选")

    statement = select(KnowledgeDocument)
    if keyword and keyword.strip():
        statement = statement.where(
            KnowledgeDocument.filename.ilike(
                f"%{escape_like(keyword.strip())}%", escape="\\"
            )
        )
    if status == "processing":
        statement = statement.where(
            KnowledgeDocument.status.in_(PROCESSING_STATUSES)
        )
    elif status:
        statement = statement.where(KnowledgeDocument.status == status)

    filtered_total = await session.scalar(
        select(func.count()).select_from(statement.subquery())
    )
    result = await session.execute(
        statement.order_by(
            KnowledgeDocument.created_at.desc(),
            KnowledgeDocument.id.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    counts = await session.execute(
        select(
            func.count(KnowledgeDocument.id).filter(
                KnowledgeDocument.status == STATUS_READY
            ),
            func.count(KnowledgeDocument.id).filter(
                KnowledgeDocument.status.in_(PROCESSING_STATUSES)
            ),
        )
    )
    ready_total, processing_total = counts.one()
    return KnowledgeDocumentListResponse(
        data=list(result.scalars().all()),
        total=filtered_total or 0,
        ready=ready_total or 0,
        processing=processing_total or 0,
    )


@router.post(
    "/documents",
    response_model=KnowledgeDocumentResponse,
    status_code=201,
)
async def upload_document(
    user: KnowledgeManager,
    session: DbSession,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=400, detail="仅支持 PDF、DOCX、MD、TXT 文件"
        )

    settings = get_settings()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    object_key = f"{uuid4().hex}{suffix}"
    target = upload_dir / object_key
    size = 0

    try:
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"文件不能超过 {settings.max_upload_mb}MB",
                    )
                output.write(chunk)
        if size == 0:
            raise HTTPException(status_code=400, detail="文件为空")
        with target.open("rb") as source:
            head = source.read(8)
        if suffix == ".pdf" and not head.startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="不是有效的 PDF 文件")
        if suffix == ".docx" and not head.startswith(b"PK"):
            raise HTTPException(status_code=400, detail="不是有效的 DOCX 文件")
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except Exception:
        target.unlink(missing_ok=True)
        raise

    document = KnowledgeDocument(
        filename=filename,
        object_key=object_key,
        mime=file.content_type or SUFFIX_MIME[suffix],
        size=size,
        status=STATUS_PENDING,
        uploaded_by=user.id,
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)
    background_tasks.add_task(process_document, document.id)
    return KnowledgeDocumentResponse(data=document)


@router.get(
    "/documents/{document_id}/status",
    response_model=KnowledgeDocumentResponse,
)
async def document_status(
    document_id: int, _: KnowledgeViewer, session: DbSession
):
    document = await get_document_or_404(session, document_id)
    return KnowledgeDocumentResponse(data=document)


@router.get("/documents/{document_id}/preview")
async def preview_document(
    document_id: int, _: KnowledgeViewer, session: DbSession
):
    document = await get_document_or_404(session, document_id)
    path = Path(get_settings().upload_dir) / document.object_key
    if not path.is_file():
        raise HTTPException(status_code=404, detail="原始文件不存在")
    mime = document.mime or "application/octet-stream"
    # 纯文本类型加 charset，避免浏览器用 GBK 渲染 UTF-8 内容乱码
    if mime.startswith("text/"):
        mime = f"{mime}; charset=utf-8"
    return FileResponse(
        path,
        media_type=mime,
        filename=document.filename,
        content_disposition_type="inline",
    )


@router.delete(
    "/documents/{document_id}",
    response_model=KnowledgeDeleteResponse,
)
async def delete_document(
    document_id: int, _: KnowledgeManager, session: DbSession
):
    document = await get_document_or_404(session, document_id)
    object_key = document.object_key
    await session.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.document_id == document_id
        )
    )
    await session.delete(document)
    await session.commit()
    path = Path(get_settings().upload_dir) / object_key
    path.unlink(missing_ok=True)
    return KnowledgeDeleteResponse(data={"id": document_id})


@router.post(
    "/documents/{document_id}/rebuild",
    response_model=KnowledgeDocumentResponse,
)
async def rebuild_document(
    document_id: int,
    _: KnowledgeManager,
    session: DbSession,
    background_tasks: BackgroundTasks,
):
    document = await get_document_or_404(session, document_id)
    await session.execute(
        delete(KnowledgeChunk).where(
            KnowledgeChunk.document_id == document_id
        )
    )
    document.status = STATUS_PENDING
    document.error = None
    await session.commit()
    await session.refresh(document)
    background_tasks.add_task(process_document, document.id)
    return KnowledgeDocumentResponse(data=document)
