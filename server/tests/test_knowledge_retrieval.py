from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.knowledge import retrieval, search
from app.models.conversation import Message


def test_keyword_terms_prefers_exact_tokens():
    assert retrieval.keyword_terms("查一下 WO-20261213-003 的报工") == [
        "WO-20261213-003"
    ]
    assert retrieval.keyword_terms("") == []


def test_keyword_terms_ignores_chinese_bigrams():
    assert retrieval.keyword_terms("切削液多久换一次") == []
    assert retrieval.keyword_terms("有没有审批相关的") == []


def test_build_search_query_adds_context_for_short_follow_up():
    history = [
        Message(role="user", content="王硕有哪些工作经历"),
        Message(role="assistant", content="王硕的工作经历如下"),
    ]
    assert (
        retrieval.build_search_query("有没有审批相关的", history)
        == "王硕有哪些工作经历 有没有审批相关的"
    )
    assert retrieval.build_search_query("那最老的呢", history) == (
        "王硕有哪些工作经历 那最老的呢"
    )
    assert (
        retrieval.build_search_query("王硕有哪些工作经历", [])
        == "王硕有哪些工作经历"
    )
    long_query = "解释一下 MES 生产工单状态流转的完整流程以及每个状态对应的操作权限说明"
    assert retrieval.build_search_query(long_query, history) == long_query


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


async def test_fusion_skips_non_postgres():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with async_sessionmaker(engine)() as session:
        assert await search.search_knowledge_fusion(session, "切削液") == []
        assert await search.search_knowledge(session, "切削液") == []
