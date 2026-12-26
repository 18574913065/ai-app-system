import logging
from pathlib import Path

from sqlalchemy import delete

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.knowledge.chunking import chunk_pages
from app.knowledge.constants import (
    MAX_CHUNKS_PER_DOCUMENT,
    STATUS_EMBEDDING,
    STATUS_FAILED,
    STATUS_PARSING,
    STATUS_READY,
)
from app.knowledge.embeddings import EmbeddingConfigError, embed_texts
from app.knowledge.parsing import (
    DocumentParseError,
    ScannedPdfError,
    parse_document,
)
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument

logger = logging.getLogger(__name__)


def error_code(exc: BaseException) -> str:
    if isinstance(exc, ScannedPdfError):
        return "scanned_pdf_unsupported"
    if isinstance(exc, EmbeddingConfigError):
        return "embedding_not_configured"
    if isinstance(exc, DocumentParseError):
        return str(exc)[:200]
    return f"processing_failed: {exc.__class__.__name__}"


async def process_document(document_id: int) -> None:
    """解析、切片、向量化并写入知识库；在后台任务中运行。"""
    settings = get_settings()
    async with SessionLocal() as session:
        document = await session.get(KnowledgeDocument, document_id)
        if document is None:
            return
        try:
            document.status = STATUS_PARSING
            document.error = None
            await session.commit()

            path = Path(settings.upload_dir) / document.object_key
            suffix = Path(document.filename).suffix.lower()
            pages = parse_document(path, suffix)
            chunks = chunk_pages(
                pages,
                settings.knowledge_chunk_size,
                settings.knowledge_chunk_overlap,
            )
            if not chunks:
                raise DocumentParseError("文档没有可用文本")
            if len(chunks) > MAX_CHUNKS_PER_DOCUMENT:
                raise DocumentParseError(
                    f"文档切片超过上限（{MAX_CHUNKS_PER_DOCUMENT}）"
                )

            # 重建时先清掉旧切片，避免失败后仍检索到旧内容。
            await session.execute(
                delete(KnowledgeChunk).where(
                    KnowledgeChunk.document_id == document_id
                )
            )
            document.status = STATUS_EMBEDDING
            await session.commit()

            vectors = await embed_texts([chunk.content for chunk in chunks])
            if len(vectors) != len(chunks):
                raise RuntimeError("向量数量与切片数量不一致")

            session.add_all(
                [
                    KnowledgeChunk(
                        document_id=document_id,
                        page=chunk.page,
                        chunk_index=chunk.index,
                        content=chunk.content,
                        embedding=vector,
                        meta={"filename": document.filename},
                    )
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ]
            )
            document.status = STATUS_READY
            document.error = None
            await session.commit()
        except Exception as exc:
            await session.rollback()
            document = await session.get(KnowledgeDocument, document_id)
            if document is not None:
                document.status = STATUS_FAILED
                document.error = error_code(exc)
                await session.commit()
            logger.exception(
                "知识库文档处理失败", extra={"document_id": document_id}
            )
