from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.knowledge.retrieval import search_knowledge_fusion


async def search_knowledge(
    session: AsyncSession, query: str, top_k: int | None = None
) -> list[dict[str, Any]]:
    """知识库检索入口：双路召回 + RRF 融合 + 重排。"""
    return await search_knowledge_fusion(session, query, top_k)
