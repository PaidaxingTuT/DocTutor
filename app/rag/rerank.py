from typing import Any

import httpx

from app.config import settings
from app.core.errors import AppError

RERANK_CONTENT_LEN = 500
RERANK_TIMEOUT = 30.0


def rerank_hits(
    query: str,
    hits: list[dict[str, Any]],
    content_len: int = RERANK_CONTENT_LEN,
) -> list[dict[str, Any]]:
    """调用重排模型对候选块重新打分排序，未返回的候选按原顺序补在后面。"""
    if not hits:
        return []

    documents = [
        f"{hit['heading_path']}\n\n{hit['content'][:content_len]}"
        for hit in hits
    ]
    try:
        response = httpx.post(
            f"{settings.reranker_base_url.rstrip('/')}/rerank",
            headers={"Authorization": f"Bearer {settings.reranker_api_key}"},
            json={
                "model": settings.reranker_model,
                "query": query,
                "documents": documents,
                "top_n": len(documents),
            },
            timeout=RERANK_TIMEOUT,
        )
        response.raise_for_status()
    except Exception as exc:
        raise AppError("重排服务调用失败", code="rerank_failed", status_code=502) from exc

    try:
        data = response.json()
    except ValueError as exc:
        raise AppError("重排服务返回格式无效", code="rerank_invalid_response", status_code=502) from exc

    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        raise AppError("重排服务返回缺少 results 列表", code="rerank_invalid_response", status_code=502)

    scored: list[tuple[float, int]] = []
    seen: set[int] = set()
    for item in results:
        if not isinstance(item, dict):
            continue
        index = item.get("index")
        if not isinstance(index, int) or not 0 <= index < len(hits) or index in seen:
            continue
        try:
            score = float(item["relevance_score"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AppError("重排服务返回了无效分数", code="rerank_invalid_response", status_code=502) from exc
        scored.append((score, index))
        seen.add(index)

    if not scored:
        raise AppError("重排服务没有返回有效候选", code="rerank_invalid_response", status_code=502)

    scored.sort(key=lambda item: (-item[0], item[1]))
    ordered: list[dict[str, Any]] = []
    for score, index in scored:
        result = dict(hits[index])
        result["rerank_score"] = score
        result["rerank_rank"] = len(ordered) + 1
        ordered.append(result)

    for index, hit in enumerate(hits):
        if index not in seen:
            result = dict(hit)
            result["rerank_score"] = 0.0
            result["rerank_rank"] = len(ordered) + 1
            ordered.append(result)

    return ordered
