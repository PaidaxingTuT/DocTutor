from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.main import app
from app.rag import service
from app.routers import rag

client = TestClient(app)


def test_ingest_success(monkeypatch):
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn

    monkeypatch.setattr(service, "get_connection", lambda: fake_conn)
    monkeypatch.setattr(service, "init_db", lambda conn: None)
    monkeypatch.setattr(service, "insert_chunks", lambda conn, doc_id, chunks: len(chunks))

    resp = client.post(
        "/rag/ingest",
        json={"doc_id": "demo", "content": "# 标题\n\n这是一段正文。"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"doc_id": "demo", "chunks_inserted": 1}


def test_ingest_empty_after_strip_returns_app_error():
    # 仅含 frontmatter，切出 0 块 -> 触发领域错误 AppError (400)
    resp = client.post(
        "/rag/ingest",
        json={"doc_id": "demo", "content": "---\ntitle: only\n---\n"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "empty_document"


def test_ingest_invalid_payload_returns_422():
    # 空 doc_id -> 交给 FastAPI/Pydantic 422 参数校验
    resp = client.post(
        "/rag/ingest",
        json={"doc_id": "", "content": "hello"},
    )
    assert resp.status_code == 422


def test_search_success(monkeypatch):
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn

    monkeypatch.setattr(rag, "get_connection", lambda: fake_conn)
    monkeypatch.setattr(rag, "register_vector", lambda conn: None)

    captured: dict = {}

    def fake_search(conn, doc_id, query, top_k=5, has_code=None):
        captured.update(doc_id=doc_id, query=query, top_k=top_k, has_code=has_code)
        return [
            {
                "id": 7,
                "heading_path": "索引 > HNSW",
                "section_index": 3,
                "chunk_index": 0,
                "has_code": True,
                "content": "```sql\nCREATE INDEX...\n```",
                "distance": 0.25,
            }
        ]

    monkeypatch.setattr(rag, "search_vector", fake_search)

    resp = client.post(
        "/rag/search",
        json={"doc_id": "demo", "query": "建索引", "top_k": 3, "has_code": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["doc_id"] == "demo"
    assert len(body["hits"]) == 1
    assert body["hits"][0]["id"] == 7
    assert body["hits"][0]["heading_path"] == "索引 > HNSW"
    assert captured == {"doc_id": "demo", "query": "建索引", "top_k": 3, "has_code": True}


def test_search_keyword_success(monkeypatch):
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    monkeypatch.setattr(rag, "get_connection", lambda: fake_conn)

    captured: dict = {}

    def fake_search(conn, doc_id, query, top_k=5, has_code=None):
        captured.update(doc_id=doc_id, query=query, top_k=top_k, has_code=has_code)
        return [
            {
                "id": 7,
                "heading_path": "索引 > 查询参数",
                "section_index": 1,
                "chunk_index": 0,
                "has_code": True,
                "content": "SET hnsw.ef_search = 80;",
                "score": 0.0607,
            }
        ]

    monkeypatch.setattr(rag, "search_keyword", fake_search)

    resp = client.post(
        "/rag/search/keyword",
        json={"doc_id": "demo", "query": "ef_search", "top_k": 3, "has_code": True},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "doc_id": "demo",
        "query": "ef_search",
        "hits": [
            {
                "id": 7,
                "heading_path": "索引 > 查询参数",
                "section_index": 1,
                "chunk_index": 0,
                "has_code": True,
                "content": "SET hnsw.ef_search = 80;",
                "score": 0.0607,
            }
        ],
    }
    assert captured == {"doc_id": "demo", "query": "ef_search", "top_k": 3, "has_code": True}


def test_search_hybrid_success(monkeypatch):
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    monkeypatch.setattr(rag, "get_connection", lambda: fake_conn)
    monkeypatch.setattr(rag, "register_vector", lambda conn: None)

    calls: dict = {}

    def fake_vector(conn, doc_id, query, top_k=5, has_code=None):
        calls["vector"] = (doc_id, query, top_k, has_code)
        return [
            {"id": 7, "heading_path": "章节7", "section_index": 1, "chunk_index": 0, "has_code": True, "content": "七", "distance": 0.1},
            {"id": 8, "heading_path": "章节8", "section_index": 2, "chunk_index": 0, "has_code": True, "content": "八", "distance": 0.2},
        ]

    def fake_keyword(conn, doc_id, query, top_k=5, has_code=None):
        calls["keyword"] = (doc_id, query, top_k, has_code)
        return [
            {"id": 8, "heading_path": "章节8", "section_index": 2, "chunk_index": 0, "has_code": True, "content": "八", "score": 0.9},
            {"id": 9, "heading_path": "章节9", "section_index": 3, "chunk_index": 0, "has_code": True, "content": "九", "score": 0.8},
        ]

    monkeypatch.setattr(rag, "search_vector", fake_vector)
    monkeypatch.setattr(rag, "search_keyword", fake_keyword)

    resp = client.post(
        "/rag/search/hybrid",
        json={"doc_id": "demo", "query": "ef_search", "top_k": 2, "has_code": True, "candidate_k": 8, "rrf_k": 30},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert [hit["id"] for hit in body["hits"]] == [8, 7]
    assert body["hits"][0] == {
        "id": 8,
        "heading_path": "章节8",
        "section_index": 2,
        "chunk_index": 0,
        "has_code": True,
        "content": "八",
        "rrf_score": 1 / 32 + 1 / 31,
        "vector_rank": 2,
        "keyword_rank": 1,
        "rerank_score": None,
        "rerank_rank": None,
    }
    assert calls["vector"] == ("demo", "ef_search", 8, True)
    assert calls["keyword"] == ("demo", "ef_search", 8, True)


def test_search_hybrid_with_rerank_success(monkeypatch):
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    monkeypatch.setattr(rag, "get_connection", lambda: fake_conn)
    monkeypatch.setattr(rag, "register_vector", lambda conn: None)

    def hit(chunk_id: int) -> dict:
        return {
            "id": chunk_id,
            "heading_path": f"章节{chunk_id}",
            "section_index": chunk_id,
            "chunk_index": 0,
            "has_code": True,
            "content": f"内容{chunk_id}",
        }

    monkeypatch.setattr(
        rag,
        "search_vector",
        lambda conn, doc_id, query, top_k=5, has_code=None: [
            {**hit(7), "distance": 0.1},
            {**hit(8), "distance": 0.2},
        ],
    )
    monkeypatch.setattr(
        rag,
        "search_keyword",
        lambda conn, doc_id, query, top_k=5, has_code=None: [
            {**hit(8), "score": 0.9},
            {**hit(9), "score": 0.8},
        ],
    )

    captured: dict = {}

    def fake_rerank(query, hits):
        captured["query"] = query
        captured["ids"] = [item["id"] for item in hits]
        return [
            {**hits[2], "rerank_score": 9.0, "rerank_rank": 1},
            {**hits[0], "rerank_score": 8.0, "rerank_rank": 2},
            {**hits[1], "rerank_score": 7.0, "rerank_rank": 3},
        ]

    monkeypatch.setattr(rag, "rerank_hits", fake_rerank)

    resp = client.post(
        "/rag/search/hybrid",
        json={
            "doc_id": "demo",
            "query": "ef_search",
            "top_k": 2,
            "candidate_k": 8,
            "rrf_k": 30,
            "rerank": True,
            "rerank_candidate_k": 3,
            "has_code": True,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert captured == {"query": "ef_search", "ids": [8, 7, 9]}
    assert [hit["id"] for hit in body["hits"]] == [9, 8]
    assert body["hits"][0]["rerank_score"] == 9.0
    assert body["hits"][0]["rerank_rank"] == 1
    assert body["hits"][1]["rrf_score"] > 0


def test_search_hybrid_without_rerank_does_not_call_reranker(monkeypatch):
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    monkeypatch.setattr(rag, "get_connection", lambda: fake_conn)
    monkeypatch.setattr(rag, "register_vector", lambda conn: None)
    monkeypatch.setattr(rag, "search_vector", lambda *args, **kwargs: [])
    monkeypatch.setattr(rag, "search_keyword", lambda *args, **kwargs: [])
    monkeypatch.setattr(rag, "rerank_hits", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("不应调用重排服务")))

    resp = client.post(
        "/rag/search/hybrid",
        json={"doc_id": "demo", "query": "ef_search"},
    )
    assert resp.status_code == 200
    assert resp.json()["hits"] == []
