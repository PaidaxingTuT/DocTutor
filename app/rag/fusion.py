from typing import Any


def rrf_fuse(
    vector_hits: list[dict[str, Any]],
    keyword_hits: list[dict[str, Any]],
    top_k: int = 5,
    k: int = 60,
) -> list[dict[str, Any]]:
    """按 RRF 公式融合两路检索结果，按块 ID 去重并保留两路排名。"""
    if top_k <= 0:
        return []

    merged: dict[int, dict[str, Any]] = {}

    def add_hits(hits: list[dict[str, Any]], rank_field: str) -> None:
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit["id"]
            item = merged.get(chunk_id)
            if item is None:
                item = {
                    key: value
                    for key, value in hit.items()
                    if key not in {"distance", "score"}
                }
                item.update(
                    {
                        "rrf_score": 0.0,
                        "vector_rank": None,
                        "keyword_rank": None,
                    }
                )
                merged[chunk_id] = item
            if item[rank_field] is None:
                item[rank_field] = rank
                item["rrf_score"] += 1.0 / (k + rank)

    add_hits(vector_hits, "vector_rank")
    add_hits(keyword_hits, "keyword_rank")

    ordered = sorted(merged.values(), key=lambda item: (-item["rrf_score"], item["id"]))
    return ordered[:top_k]
