import hashlib
import logging
import math
import re

import httpx
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingConfigError(RuntimeError):
    """未配置可用的 embedding 服务。"""


class EmbeddingRequestError(RuntimeError):
    """embedding 服务返回错误。"""


def resolve_provider() -> str:
    settings = get_settings()
    if settings.embedding_provider == "auto":
        return "dashscope" if settings.dashscope_api_key else "fake"
    return settings.embedding_provider


def fake_embedding(text: str, dim: int) -> list[float]:
    """确定性特征哈希向量，仅用于本地联调，不调用外部服务。

    使用字符 unigram + bigram 做 signed feature hashing，让文本越相似、
    余弦相似度越高，便于在没有通义 Key 时验证整条检索链路。
    """
    normalized = re.sub(r"\s+", "", text.lower())
    if not normalized:
        normalized = "empty"
    vector = [0.0] * dim
    grams = list(normalized)
    grams.extend(normalized[index : index + 2] for index in range(len(normalized) - 1))
    for gram in grams:
        digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
        value = int.from_bytes(digest, "big")
        index = value % dim
        sign = 1.0 if value & (1 << 63) else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(item * item for item in vector))
    if norm == 0:
        return vector
    return [item / norm for item in vector]


@retry(
    retry=retry_if_exception_type(EmbeddingRequestError),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    reraise=True,
)
async def _request_embeddings(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    payload = {
        "model": settings.embedding_model,
        "input": texts,
        "dimensions": settings.embedding_dim,
        "encoding_format": "float",
    }
    url = f"{settings.dashscope_base_url.rstrip('/')}/embeddings"
    headers = {
        "Authorization": f"Bearer {settings.dashscope_api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(
                settings.embedding_timeout_seconds, connect=10.0
            ),
            trust_env=settings.embedding_trust_env,
        ) as client:
            response = await client.post(url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise EmbeddingRequestError(
            f"无法连接 embedding 服务：{exc.__class__.__name__}"
        ) from exc

    if response.status_code != 200:
        body = response.text[:300]
        raise EmbeddingRequestError(
            f"embedding 服务返回 {response.status_code}: {body}"
        )
    try:
        data = response.json()["data"]
        items = sorted(data, key=lambda item: item.get("index", 0))
        vectors = [item["embedding"] for item in items]
    except (KeyError, TypeError, ValueError) as exc:
        raise EmbeddingRequestError("embedding 服务返回格式异常") from exc
    if len(vectors) != len(texts):
        raise EmbeddingRequestError("embedding 返回数量与输入不一致")
    return vectors


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    provider = resolve_provider()
    if provider == "fake":
        return [fake_embedding(text, settings.embedding_dim) for text in texts]
    if not settings.dashscope_api_key:
        raise EmbeddingConfigError("服务端未配置 DASHSCOPE_API_KEY")

    vectors: list[list[float]] = []
    batch_size = settings.embedding_batch_size
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        batch_vectors = await _request_embeddings(batch)
        for vector in batch_vectors:
            if len(vector) != settings.embedding_dim:
                raise EmbeddingRequestError(
                    f"embedding 维度不符：期望 {settings.embedding_dim}"
                )
        vectors.extend(batch_vectors)
    return vectors


async def embed_query(text: str) -> list[float]:
    vectors = await embed_texts([text])
    return vectors[0]
