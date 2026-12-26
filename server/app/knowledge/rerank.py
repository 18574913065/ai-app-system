import logging
from typing import Any

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class RerankRequestError(RuntimeError):
    """重排服务返回错误。"""


def apply_rerank(
    candidates: list[dict[str, Any]],
    results: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """按重排结果重排候选，忽略越界与重复的索引。"""
    ordered: list[dict[str, Any]] = []
    seen: set[int] = set()
    for result in results:
        index = result.get("index")
        if not isinstance(index, int) or not 0 <= index < len(candidates):
            continue
        if index in seen:
            continue
        seen.add(index)
        item = dict(candidates[index])
        score = result.get("relevance_score")
        if isinstance(score, (int, float)) and not isinstance(score, bool):
            item["rerank_score"] = round(float(score), 4)
        ordered.append(item)
    if not ordered:
        return candidates[:limit]
    return ordered[:limit]


@retry(
    retry=retry_if_exception_type(RerankRequestError),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
async def _request_rerank(
    query: str, documents: list[str], top_n: int
) -> list[dict[str, Any]]:
    settings = get_settings()
    url = (
        f"{settings.rerank_base_url.rstrip('/')}"
        "/services/rerank/text-rerank/text-rerank"
    )
    payload = {
        "model": settings.rerank_model,
        "input": {"query": query, "documents": documents},
        "parameters": {"top_n": top_n, "return_documents": False},
    }
    headers = {
        "Authorization": f"Bearer {settings.dashscope_api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(
                settings.rerank_timeout_seconds, connect=10.0
            ),
            trust_env=settings.embedding_trust_env,
        ) as client:
            response = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise RerankRequestError(
            f"无法连接重排服务：{exc.__class__.__name__}"
        ) from exc

    if response.status_code != 200:
        body = response.text[:300]
        raise RerankRequestError(
            f"重排服务返回 {response.status_code}: {body}"
        )
    try:
        data = response.json()
        output = data.get("output") or {}
        results = output.get("results") or data.get("results") or []
    except (TypeError, ValueError) as exc:
        raise RerankRequestError("重排服务返回格式异常") from exc
    if not isinstance(results, list):
        raise RerankRequestError("重排服务返回格式异常")
    return results


async def rerank_sources(
    query: str,
    candidates: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    """对向量检索候选重排；未开启、配置缺失或调用失败时保持原顺序。"""
    if not candidates:
        return []
    settings = get_settings()
    if not settings.rerank_enabled or len(candidates) == 1:
        return candidates[:limit]
    if not settings.dashscope_api_key:
        logger.warning("已开启知识库重排，但未配置 DASHSCOPE_API_KEY，跳过重排")
        return candidates[:limit]

    documents = [str(item.get("snippet") or "") for item in candidates]
    try:
        results = await _request_rerank(query, documents, limit)
    except RerankRequestError as exc:
        logger.warning("知识库重排失败，退回向量排序：%s", exc)
        return candidates[:limit]
    return apply_rerank(candidates, results, limit)
