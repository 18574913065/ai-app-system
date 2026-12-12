from app.knowledge.chunking import split_text
from app.knowledge.embeddings import fake_embedding
from app.knowledge.rerank import apply_rerank


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=True))


def test_split_text_respects_target_size_and_produces_multiple_chunks():
    text = "设备保养规范要求定期更换滤芯并记录。 " * 80
    chunks = split_text(text, size=200, overlap=40)
    assert len(chunks) > 1
    assert all(len(chunk) <= 320 for chunk in chunks)
    assert all(chunk.strip() for chunk in chunks)


def test_fake_embedding_is_deterministic_and_dimensionally_correct():
    first = fake_embedding("CNC 加工中心保养", 1024)
    second = fake_embedding("CNC 加工中心保养", 1024)
    assert len(first) == 1024
    assert first == second


def test_fake_embedding_gives_similar_text_higher_similarity():
    base = fake_embedding("CNC 加工中心每 500 小时更换切削液滤芯", 1024)
    similar = fake_embedding("加工中心需要每 500 小时更换滤芯", 1024)
    unrelated = fake_embedding("员工报销流程与差旅标准", 1024)
    assert cosine(base, similar) > cosine(base, unrelated)


def test_apply_rerank_orders_by_score_and_ignores_bad_indexes():
    candidates = [
        {"chunk_id": 1, "snippet": "滤芯更换周期"},
        {"chunk_id": 2, "snippet": "差旅报销标准"},
        {"chunk_id": 3, "snippet": "设备保养记录"},
    ]
    results = [
        {"index": 2, "relevance_score": 0.91},
        {"index": 0, "relevance_score": 0.73},
        {"index": 9, "relevance_score": 0.99},
        {"index": 2, "relevance_score": 0.11},
    ]
    ordered = apply_rerank(candidates, results, limit=2)
    assert [item["chunk_id"] for item in ordered] == [3, 1]
    assert ordered[0]["rerank_score"] == 0.91


def test_apply_rerank_falls_back_when_results_empty():
    candidates = [{"chunk_id": 1}, {"chunk_id": 2}]
    assert apply_rerank(candidates, [], limit=1) == [{"chunk_id": 1}]
