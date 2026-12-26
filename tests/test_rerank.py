import pytest

from app.core.errors import AppError
from app.rag import rerank


def make_hit(index: int, content: str = "") -> dict:
    return {
        "id": index + 100,
        "heading_path": f"章节{index}",
        "section_index": index,
        "chunk_index": 0,
        "has_code": False,
        "content": content or f"内容{index}",
        "rrf_score": 0.03,
        "vector_rank": index + 1,
        "keyword_rank": None,
    }


class FakeResponse:
    def __init__(self, data=None, json_error: bool = False, http_error: bool = False):
        self.data = data
        self.json_error = json_error
        self.http_error = http_error

    def raise_for_status(self):
        if self.http_error:
            raise RuntimeError("http error")

    def json(self):
        if self.json_error:
            raise ValueError("invalid json")
        return self.data


def test_rerank_hits_calls_reranker_and_appends_missing_candidates(monkeypatch):
    captured: dict = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse(
            {
                "results": [
                    {"index": 0, "relevance_score": 0.2},
                    {"index": 2, "relevance_score": 0.9},
                ]
            }
        )

    monkeypatch.setattr(rerank.httpx, "post", fake_post)

    hits = [make_hit(0, "abcdEFGHIJ"), make_hit(1), make_hit(2)]
    results = rerank.rerank_hits("问题", hits, content_len=4)

    assert [item["id"] for item in results] == [102, 100, 101]
    assert [item["rerank_rank"] for item in results] == [1, 2, 3]
    assert [item["rerank_score"] for item in results] == [0.9, 0.2, 0.0]
    assert results[0]["rrf_score"] == 0.03
    assert captured["url"] == f"{rerank.settings.reranker_base_url}/rerank"
    assert captured["headers"] == {"Authorization": f"Bearer {rerank.settings.reranker_api_key}"}
    assert captured["json"]["model"] == rerank.settings.reranker_model
    assert captured["json"]["query"] == "问题"
    assert captured["json"]["top_n"] == 3
    assert captured["json"]["documents"][0] == "章节0\n\nabcd"
    assert "EFGHIJ" not in captured["json"]["documents"][0]
    assert captured["timeout"] == rerank.RERANK_TIMEOUT


def test_rerank_hits_empty_returns_empty(monkeypatch):
    monkeypatch.setattr(
        rerank.httpx,
        "post",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("空候选不应调用重排服务")),
    )
    assert rerank.rerank_hits("问题", []) == []


@pytest.mark.parametrize(
    "response",
    [
        FakeResponse(http_error=True),
        FakeResponse(json_error=True),
        FakeResponse({"results": []}),
        FakeResponse({"result": []}),
        FakeResponse({"results": [{"index": 9, "relevance_score": 0.9}]}),
        FakeResponse({"results": [{"index": 0}]}),
        FakeResponse({"results": [{"index": 0, "relevance_score": "bad"}]}),
    ],
)
def test_rerank_hits_invalid_response_raises(monkeypatch, response):
    monkeypatch.setattr(rerank.httpx, "post", lambda *args, **kwargs: response)

    expected_code = "rerank_failed" if response.http_error else "rerank_invalid_response"
    with pytest.raises(AppError) as error:
        rerank.rerank_hits("问题", [make_hit(0)])
    assert error.value.code == expected_code
    assert error.value.status_code == 502


def test_rerank_hits_api_error_raises(monkeypatch):
    def fake_post(url, **kwargs):
        raise RuntimeError("network error")

    monkeypatch.setattr(rerank.httpx, "post", fake_post)

    with pytest.raises(AppError) as error:
        rerank.rerank_hits("问题", [make_hit(0)])
    assert error.value.code == "rerank_failed"
    assert error.value.status_code == 502
