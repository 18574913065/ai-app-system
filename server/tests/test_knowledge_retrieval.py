import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.knowledge import retrieval, search


def test_keyword_terms_prefers_exact_tokens():
    assert retrieval.keyword_terms("查一下 WO-20261213-003 的报工") == [
        "WO-20261213-003"
    ]
    assert retrieval.keyword_terms("") == []


def test_keyword_terms_falls_back_to_cjk_bigrams():
    terms = retrieval.keyword_terms("切削液多久换一次")
    assert terms[0] == "切削"
    assert len(terms) <= retrieval.MAX_KEYWORD_TERMS


def test_dialect_name_reads_session_bind():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session = async_sessionmaker(engine)()
    assert retrieval.dialect_name(session) == "sqlite"


def test_reciprocal_rank_fusion_orders_by_rank_consensus():
    from llama_index.core.schema import NodeWithScore, TextNode

    def node(chunk_id: int) -> NodeWithScore:
        return NodeWithScore(
            node=TextNode(text="x", metadata={"chunk_id": chunk_id}), score=0.0
        )

    fused = retrieval.reciprocal_rank_fusion(
        [[node(1), node(2)], [node(2), node(3)]], k=60
    )
    # 2 号两路都命中且排名靠前，融合后应排第一
    assert [item.node.metadata["chunk_id"] for item in fused] == [2, 1, 3]


async def test_fusion_skips_non_postgres(monkeypatch: pytest.MonkeyPatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with async_sessionmaker(engine)() as session:
        assert await search.search_knowledge_fusion(session, "切削液") == []
        assert await search.search_knowledge(session, "切削液") == []


async def test_search_knowledge_switches_engine(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    async def fake_fusion(session, query, top_k=None):
        calls.append("fusion")
        return []

    async def fake_vector(session, query, top_k=None):
        calls.append("vector")
        return []

    monkeypatch.setattr(search, "search_knowledge_fusion", fake_fusion)
    monkeypatch.setattr(search, "search_knowledge_vector", fake_vector)

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    settings = get_settings()
    async with async_sessionmaker(engine)() as session:
        monkeypatch.setattr(settings, "retrieval_engine", "legacy")
        await search.search_knowledge(session, "q")
        monkeypatch.setattr(settings, "retrieval_engine", "fusion")
        await search.search_knowledge(session, "q")

    assert calls == ["vector", "fusion"]
