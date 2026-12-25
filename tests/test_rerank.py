from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.rag import rerank


def make_hit(chunk_id: int, content: str = "") -> dict:
    return {
        "id": chunk_id,
        "heading_path": f"章节{chunk_id}",
        "section_index": chunk_id,
        "chunk_index": 0,
        "has_code": False,
        "content": content or f"内容{chunk_id}",
        "rrf_score": 0.03,
        "vector_rank": 1,
        "keyword_rank": None,
    }


def test_llm_rerank_reorders_and_appends_missing_candidates(monkeypatch):
    captured: dict = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content='{"ranking": [{"id": 3, "score": 9}, {"id": 1, "score": 2}]}'
                        )
                    )
                ]
            )

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions())
    )
    monkeypatch.setattr(rerank, "get_llm_client", lambda: fake_client)

    hits = [make_hit(1, "abcdEFGHIJ"), make_hit(2), make_hit(3)]
    results = rerank.llm_rerank("问题", hits, content_len=4)

    assert [item["id"] for item in results] == [3, 1, 2]
    assert [item["rerank_rank"] for item in results] == [1, 2, 3]
    assert [item["rerank_score"] for item in results] == [9.0, 2.0, 0.0]
    assert results[0]["rrf_score"] == 0.03
    assert captured["model"] == rerank.settings.llm_model
    assert captured["temperature"] == 0
    assert captured["response_format"] == {"type": "json_object"}
    assert len(captured["messages"]) > 2
    assert "abcd" in captured["messages"][-1]["content"]
    assert "EFGHIJ" not in captured["messages"][-1]["content"]


def test_llm_rerank_empty_hits_returns_empty(monkeypatch):
    monkeypatch.setattr(
        rerank,
        "get_llm_client",
        lambda: (_ for _ in ()).throw(AssertionError("空候选不应调用模型")),
    )
    assert rerank.llm_rerank("问题", []) == []


@pytest.mark.parametrize("content", ["not json", '{"result": []}', "[]"])
def test_llm_rerank_invalid_response_raises(monkeypatch, content):
    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setattr(rerank, "get_llm_client", lambda: fake_client)

    with pytest.raises(AppError) as error:
        rerank.llm_rerank("问题", [make_hit(1)])
    assert error.value.code == "rerank_invalid_response"
    assert error.value.status_code == 502


def test_llm_rerank_api_error_raises(monkeypatch):
    class FakeCompletions:
        def create(self, **kwargs):
            raise RuntimeError("network error")

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    monkeypatch.setattr(rerank, "get_llm_client", lambda: fake_client)

    with pytest.raises(AppError) as error:
        rerank.llm_rerank("问题", [make_hit(1)])
    assert error.value.code == "rerank_failed"
    assert error.value.status_code == 502
