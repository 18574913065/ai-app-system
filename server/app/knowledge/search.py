import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.knowledge.embeddings import EmbeddingConfigError, embed_query
from app.knowledge.rerank import rerank_sources
from app.knowledge.retrieval import dialect_name, search_knowledge_fusion
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument

logger = logging.getLogger(__name__)


async def search_knowledge_vector(
    session: AsyncSession, query: str, top_k: int | None = None
) -> list[dict[str, Any]]:
    """纯向量检索知识库，返回可直接用于引用展示的来源列表。"""
    settings = get_settings()
    if not query.strip() or dialect_name(session) != "postgresql":
        return []
    try:
        vector = await embed_query(query)
    except EmbeddingConfigError:
        logger.warning("知识库未配置 embedding，跳过检索")
        return []

    distance = KnowledgeChunk.embedding.cosine_distance(vector)
    statement = (
        select(
            KnowledgeChunk,
            KnowledgeDocument.filename,
            distance.label("distance"),
        )
        .join(
            KnowledgeDocument,
            KnowledgeChunk.document_id == KnowledgeDocument.id,
        )
        .where(KnowledgeDocument.status == "ready")
        .order_by(distance)
        .limit(settings.knowledge_candidate_k)
    )
    rows = (await session.execute(statement)).all()

    limit = top_k or settings.knowledge_top_k
    candidates: list[dict[str, Any]] = []
    for chunk, filename, raw_distance in rows:
        similarity = 1.0 - float(raw_distance)
        if similarity < settings.knowledge_min_similarity:
            continue
        candidates.append(
            {
                "document_id": chunk.document_id,
                "chunk_id": chunk.id,
                "filename": filename,
                "page": chunk.page,
                "snippet": chunk.content[:300],
                "similarity": round(similarity, 4),
            }
        )
    return await rerank_sources(query, candidates, limit)


async def search_knowledge(
    session: AsyncSession, query: str, top_k: int | None = None
) -> list[dict[str, Any]]:
    """按灰度开关选择检索引擎。"""
    if get_settings().retrieval_engine == "fusion":
        return await search_knowledge_fusion(session, query, top_k)
    return await search_knowledge_vector(session, query, top_k)
