import pytest

from app.rag.fusion import rrf_fuse


def make_hit(chunk_id: int, content: str = "") -> dict:
    return {
        "id": chunk_id,
        "heading_path": f"章节{chunk_id}",
        "section_index": chunk_id,
        "chunk_index": 0,
        "has_code": False,
        "content": content or f"内容{chunk_id}",
    }


def test_rrf_fuse_merges_overlapping_hits_and_keeps_ranks():
    vector_hits = [
        {**make_hit(1), "distance": 0.1},
        {**make_hit(2), "distance": 0.2},
    ]
    keyword_hits = [
        {**make_hit(2), "score": 0.9},
        {**make_hit(3), "score": 0.8},
    ]

    results = rrf_fuse(vector_hits, keyword_hits, top_k=5, k=60)

    assert [item["id"] for item in results] == [2, 1, 3]
    assert results[0]["vector_rank"] == 2
    assert results[0]["keyword_rank"] == 1
    assert results[0]["rrf_score"] == pytest.approx(1 / 62 + 1 / 61)
    assert results[1]["vector_rank"] == 1
    assert results[1]["keyword_rank"] is None
    assert results[2]["vector_rank"] is None
    assert results[2]["keyword_rank"] == 2
    assert all("distance" not in item and "score" not in item for item in results)


def test_rrf_fuse_handles_empty_results():
    assert rrf_fuse([], [], top_k=5) == []
    assert rrf_fuse([make_hit(1)], [], top_k=5)[0]["vector_rank"] == 1
    assert rrf_fuse([], [make_hit(1)], top_k=5)[0]["keyword_rank"] == 1


def test_rrf_fuse_uses_k_and_top_k():
    results = rrf_fuse([make_hit(1), make_hit(2)], [], top_k=1, k=10)
    assert len(results) == 1
    assert results[0]["id"] == 1
    assert results[0]["rrf_score"] == pytest.approx(1 / 11)


def test_rrf_fuse_breaks_ties_by_id():
    results = rrf_fuse([make_hit(2)], [make_hit(1)], top_k=5, k=60)
    assert [item["id"] for item in results] == [1, 2]
