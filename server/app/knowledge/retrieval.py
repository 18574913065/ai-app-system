"""知识库检索：向量 + 关键词双路召回，经 LlamaIndex RRF 融合后重排。"""

import logging
import re
from typing import Any

from llama_index.core.retrievers import BaseRetriever
from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.knowledge.embeddings import EmbeddingConfigError, embed_query
from app.knowledge.rerank import rerank_sources
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument

logger = logging.getLogger(__name__)

# 工单号、设备型号这类精确词才走关键词召回，避免中文泛词误命中大文档。
TERM_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-_/]*")
MAX_KEYWORD_TERMS = 8
FOLLOW_UP_HINTS = (
    "它",
    "这个",
    "那个",
    "这些",
    "那些",
    "相关",
    "还有",
    "另外",
    "呢",
    "是否",
    "有没有",
    "哪个",
    "哪些",
    "最",
    "再",
)
MAX_CONTEXT_CHARS = 120


def dialect_name(session: AsyncSession) -> str:
    bind = session.get_bind()
    sync_engine = getattr(bind, "sync_engine", bind)
    return getattr(getattr(sync_engine, "dialect", None), "name", "")


def keyword_terms(query: str) -> list[str]:
    """抽取工单号、设备型号等精确词；纯中文问句交给向量语义召回。"""
    text = query.strip()
    if not text:
        return []
    return [item for item in TERM_PATTERN.findall(text) if len(item) >= 3][
        :MAX_KEYWORD_TERMS
    ]


def build_search_query(content: str, history: list[Any]) -> str:
    """追问时拼接上一轮用户问题，避免“有没有审批相关的”丢失主体。"""
    text = content.strip()
    if not text or len(text) > 30:
        return text
    if not any(hint in text for hint in FOLLOW_UP_HINTS):
        return text
    previous = ""
    for message in reversed(history):
        if getattr(message, "role", None) == "user":
            previous = str(getattr(message, "content", "")).strip()
            if previous:
                break
    if not previous or previous == text:
        return text
    return f"{previous[:MAX_CONTEXT_CHARS]} {text}"


class ChunkRetriever(BaseRetriever):
    """把 knowledge_chunks 表包装成 LlamaIndex 可融合的检索器。"""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__()
        self._session = session
        # chunk_id -> 该路召回给出的相关性分数
        self.scores: dict[int, float] = {}

    def to_node(self, chunk: KnowledgeChunk, filename: str) -> TextNode:
        # metadata 必须两路完全一致，RRF 依赖 node.hash 去重。
        return TextNode(
            id_=str(chunk.id),
            text=chunk.content[:300],
            metadata={
                "document_id": chunk.document_id,
                "chunk_id": chunk.id,
                "filename": filename,
                "page": chunk.page,
                "snippet": chunk.content[:300],
            },
        )

    async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        raise NotImplementedError

    def _retrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        # 融合器统一走异步路径，同步接口不提供。
        raise NotImplementedError("知识库检索只支持异步调用")


class VectorChunkRetriever(ChunkRetriever):
    async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        settings = get_settings()
        vector = await embed_query(query_bundle.query_str)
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
        rows = (await self._session.execute(statement)).all()

        results: list[NodeWithScore] = []
        for chunk, filename, raw_distance in rows:
            similarity = 1.0 - float(raw_distance)
            if similarity < settings.knowledge_min_similarity:
                continue
            self.scores[chunk.id] = similarity
            results.append(
                NodeWithScore(
                    node=self.to_node(chunk, filename), score=similarity
                )
            )
        return results


class KeywordChunkRetriever(ChunkRetriever):
    async def _aretrieve(self, query_bundle: QueryBundle) -> list[NodeWithScore]:
        terms = keyword_terms(query_bundle.query_str)
        if not terms:
            return []
        settings = get_settings()
        statement = (
            select(KnowledgeChunk, KnowledgeDocument.filename)
            .join(
                KnowledgeDocument,
                KnowledgeChunk.document_id == KnowledgeDocument.id,
            )
            .where(
                KnowledgeDocument.status == "ready",
                or_(
                    *[
                        KnowledgeChunk.content.ilike(f"%{term}%")
                        for term in terms
                    ]
                ),
            )
            .limit(settings.knowledge_keyword_candidate_k)
        )
        rows = (await self._session.execute(statement)).all()

        scored: list[tuple[float, KnowledgeChunk, str]] = []
        for chunk, filename in rows:
            content = chunk.content.lower()
            hits = sum(1 for term in terms if term.lower() in content)
            if not hits:
                continue
            scored.append((hits / len(terms), chunk, filename))
        scored.sort(key=lambda item: item[0], reverse=True)

        results: list[NodeWithScore] = []
        for ratio, chunk, filename in scored:
            self.scores[chunk.id] = ratio
            results.append(
                NodeWithScore(node=self.to_node(chunk, filename), score=ratio)
            )
        return results


def reciprocal_rank_fusion(
    arms: list[list[NodeWithScore]], k: int
) -> list[NodeWithScore]:
    """RRF：按各路子结果的排名累加 1/(k+rank)，多路命中且靠前的切片胜出。"""
    scores: dict[int, float] = {}
    nodes: dict[int, TextNode] = {}
    for arm in arms:
        for rank, item in enumerate(arm, start=1):
            chunk_id = item.node.metadata["chunk_id"]
            nodes[chunk_id] = item.node
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    ordered = sorted(scores.items(), key=lambda pair: pair[1], reverse=True)
    return [
        NodeWithScore(node=nodes[chunk_id], score=score)
        for chunk_id, score in ordered
    ]


async def search_knowledge_fusion(
    session: AsyncSession, query: str, top_k: int | None = None
) -> list[dict[str, Any]]:
    """双路召回 + RRF 融合 + 重排，输出结构与旧向量检索完全一致。"""
    settings = get_settings()
    if not query.strip() or dialect_name(session) != "postgresql":
        return []

    vector_retriever = VectorChunkRetriever(session)
    keyword_retriever = KeywordChunkRetriever(session)
    arms: list[list[NodeWithScore]] = []
    for retriever in (vector_retriever, keyword_retriever):
        try:
            arms.append(await retriever.aretrieve(query))
        except EmbeddingConfigError:
            logger.warning("知识库未配置 embedding，跳过向量召回")
        except Exception:
            # 单路异常只降级该路，避免整条问答链路中断。
            logger.exception("知识库检索失败：%s", retriever.__class__.__name__)
    if not arms:
        return []

    nodes = reciprocal_rank_fusion(arms, settings.knowledge_rrf_k)
    limit = top_k or settings.knowledge_top_k
    candidates: list[dict[str, Any]] = []
    for node in nodes[: settings.knowledge_candidate_k]:
        chunk_id = node.node.metadata["chunk_id"]
        similarity = vector_retriever.scores.get(chunk_id)
        if similarity is None:
            # 仅关键词命中的切片，用命中词占比作为近似相似度。
            similarity = keyword_retriever.scores.get(chunk_id, 0.0)
        candidate = dict(node.node.metadata)
        candidate["similarity"] = round(similarity, 4)
        candidates.append(candidate)
    reranked = await rerank_sources(query, candidates, limit)
    if settings.rerank_enabled:
        # 重排后过滤低分结果，宁可少返回也不把无关大文档当来源。
        reranked = [
            item
            for item in reranked
            if float(item.get("rerank_score", 1.0))
            >= settings.knowledge_min_rerank_score
        ]
    return reranked
