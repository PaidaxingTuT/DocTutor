from types import SimpleNamespace
from unittest.mock import MagicMock

from app.rag import embed, store


def test_embed_texts_empty():
    assert embed.embed_texts([]) == []


def test_embed_texts_batches_and_preserves_order(monkeypatch):
    calls: list[list[str]] = []

    class FakeEmbeddings:
        def create(self, *, model: str, input: list[str]):
            calls.append(input)
            # 故意倒序返回 item.index，验证按 index 还原顺序
            data = [
                SimpleNamespace(index=i, embedding=[float(len(text))])
                for i, text in reversed(list(enumerate(input)))
            ]
            return SimpleNamespace(data=data)

    fake_client = SimpleNamespace(embeddings=FakeEmbeddings())
    monkeypatch.setattr(embed, "get_embed_client", lambda: fake_client)

    vectors = embed.embed_texts(["a", "bb", "ccc", "dddd", "eeeee"], batch_size=2)
    assert calls == [["a", "bb"], ["ccc", "dddd"], ["eeeee"]]
    assert vectors == [[1.0], [2.0], [3.0], [4.0], [5.0]]


def test_insert_chunks_persists_file_source_and_defaults_for_legacy_chunks(monkeypatch):
    monkeypatch.setattr(store, "embed_texts", lambda texts: [[0.1, 0.2] for _ in texts])
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    chunk = {"heading_path": "索引", "text": "向量检索"}
    for source in ({"source_type": "docx", "filename": "讲义.docx"}, {}):
        assert store.insert_chunks(conn, "demo", [{**chunk, **source}]) == 1
        sql, rows = cur.executemany.call_args.args
        assert "source_type, filename" in sql
        assert rows[0][-2:] == (source.get("source_type", "markdown"), source.get("filename"))


def test_insert_chunks_empty_deletes_old_and_returns_zero():
    cur = MagicMock()
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    count = store.insert_chunks(conn, "doc-1", [])
    assert count == 0
    cur.execute.assert_called_once_with("DELETE FROM doc_chunk WHERE doc_id = %s", ("doc-1",))
    cur.executemany.assert_not_called()
    conn.commit.assert_called_once()


def test_search_vector_with_has_code_filter(monkeypatch):
    monkeypatch.setattr(store, "embed_texts", lambda texts: [[0.1, 0.2]])

    cur = MagicMock()
    cur.fetchall.return_value = [
        (7, "索引 > HNSW", 2, 0, True, "```sql\nCREATE INDEX...\n```", 0.1234),
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    results = store.search_vector(conn, "doc-1", "怎么建索引", top_k=3, has_code=True)
    assert len(results) == 1
    assert results[0]["id"] == 7
    assert results[0]["heading_path"] == "索引 > HNSW"
    assert results[0]["has_code"] is True
    assert results[0]["distance"] == 0.1234

    sql, params = cur.execute.call_args.args
    assert "has_code = %s" in sql
    assert "ORDER BY distance ASC, id ASC" in sql
    assert params[1:] == ["doc-1", True, 3]


def test_search_keyword_with_has_code_filter():
    cur = MagicMock()
    cur.fetchall.return_value = [
        (7, "索引 > HNSW", 2, 0, True, "SET hnsw.ef_search = 80;", 0.0607),
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    results = store.search_keyword(conn, "doc-1", "ef_search", top_k=3, has_code=True)
    assert results == [
        {
            "id": 7,
            "heading_path": "索引 > HNSW",
            "section_index": 2,
            "chunk_index": 0,
            "has_code": True,
            "content": "SET hnsw.ef_search = 80;",
            "score": 0.0607,
        }
    ]

    sql, params = cur.execute.call_args.args
    assert "websearch_to_tsquery(" in sql
    assert "regexp_replace(%s, '[._/-]+', ' ', 'g')" in sql
    assert "tsv @@ q.query" in sql
    assert "has_code = %s" in sql
    assert "ORDER BY score DESC, id ASC" in sql
    assert params == ["ef_search", "doc-1", True, 3]


def test_search_keyword_without_has_code_filter():
    cur = MagicMock()
    cur.fetchall.return_value = []
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    assert store.search_keyword(conn, "doc-1", "ef_search", top_k=2) == []

    sql, params = cur.execute.call_args.args
    assert "has_code = %s" not in sql
    assert params == ["ef_search", "doc-1", 2]
