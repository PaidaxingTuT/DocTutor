import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector

from app.config import settings
from app.rag.embed import embed_texts


def get_connection() -> psycopg.Connection:
    """创建到 pgvector 数据库的连接"""
    return psycopg.connect(settings.database_url)


def init_db(conn: psycopg.Connection) -> None:
    """启用 pgvector 扩展、建表（兼容旧表补列）并创建向量和全文索引"""
    embed_dim = int(settings.embed_dim)

    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")

        cur.execute(  # pyright: ignore[reportCallIssue]
            f"""
            CREATE TABLE IF NOT EXISTS doc_chunk (
                id bigserial PRIMARY KEY,
                doc_id text NOT NULL,
                source_type text NOT NULL DEFAULT 'markdown',
                filename text,
                heading_path text NOT NULL,
                section_index int NOT NULL DEFAULT 0,
                chunk_index int NOT NULL DEFAULT 0,
                char_count int NOT NULL DEFAULT 0,
                has_code boolean NOT NULL DEFAULT false,
                content text NOT NULL,
                embedding vector({embed_dim}),
                -- 把标识符分隔符转成空格，避免 ef_search 和 hnsw.ef_search 被拆成不同词项。
                tsv tsvector GENERATED ALWAYS AS (
                    to_tsvector('simple', regexp_replace(content, '[._/-]+', ' ', 'g'))
                ) STORED
            );
            """
        )

        # 旧版本仅支持 Markdown 正文，存量记录沿用这个来源类型。
        cur.execute("ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS source_type text NOT NULL DEFAULT 'markdown';")
        cur.execute("ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS filename text;")
        cur.execute("ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS section_index int NOT NULL DEFAULT 0;")
        cur.execute("ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS chunk_index int NOT NULL DEFAULT 0;")
        cur.execute("ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS char_count int NOT NULL DEFAULT 0;")
        cur.execute("ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS has_code boolean NOT NULL DEFAULT false;")
        cur.execute(
            """
            ALTER TABLE doc_chunk ADD COLUMN IF NOT EXISTS tsv tsvector
            GENERATED ALWAYS AS (
                to_tsvector('simple', regexp_replace(content, '[._/-]+', ' ', 'g'))
            ) STORED;
            """
        )

        cur.execute("CREATE INDEX IF NOT EXISTS idx_doc_chunk_doc_id ON doc_chunk (doc_id);")
        # vector_cosine_ops 必须与查询时的余弦距离算子 <=> 配套，否则索引无法命中
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_doc_chunk_embedding_hnsw
            ON doc_chunk USING hnsw (embedding vector_cosine_ops);
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_doc_chunk_tsv_gin
            ON doc_chunk USING GIN (tsv);
            """
        )

    conn.commit()
    # 必须在 CREATE EXTENSION 之后注册 Vector 类型编解码器
    register_vector(conn)


def insert_chunks(
    conn: psycopg.Connection,
    doc_id: str,
    chunks: list[dict],
) -> int:
    """批量生成向量并写入 doc_chunk 表（幂等：先删同名 doc_id 旧数据）"""
    with conn.cursor() as cur:
        cur.execute("DELETE FROM doc_chunk WHERE doc_id = %s", (doc_id,))

        if not chunks:
            conn.commit()
            return 0

        vectors = embed_texts([c["text"] for c in chunks])
        rows = [
            (
                doc_id,
                c["heading_path"],
                c.get("section_index", 0),
                c.get("chunk_index", 0),
                c.get("char_count", len(c["text"])),
                bool(c.get("has_code", False)),
                c["text"],
                Vector(vec),
                c.get("source_type", "markdown"),
                c.get("filename"),
            )
            for c, vec in zip(chunks, vectors)
        ]

        cur.executemany(
            """
            INSERT INTO doc_chunk (
                doc_id, heading_path, section_index, chunk_index,
                char_count, has_code, content, embedding, source_type, filename
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            rows,
        )

    conn.commit()
    return len(rows)


def search_vector(
    conn: psycopg.Connection,
    doc_id: str,
    query: str,
    top_k: int = 5,
    has_code: bool | None = None,
) -> list[dict]:
    """按余弦距离检索最相似的 chunk，支持可选 has_code 元数据过滤"""
    q_vector = Vector(embed_texts([query])[0])

    conditions = ["doc_id = %s"]
    params: list = [q_vector, doc_id]

    if has_code is not None:
        conditions.append("has_code = %s")
        params.append(has_code)

    params.append(top_k)
    where_clause = " AND ".join(conditions)

    sql = f"""
        SELECT id, heading_path, section_index, chunk_index, has_code, content,
               (embedding <=> %s) AS distance
        FROM doc_chunk
        WHERE {where_clause}
        ORDER BY distance ASC, id ASC
        LIMIT %s
    """

    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    return [
        {
            "id": row[0],
            "heading_path": row[1],
            "section_index": row[2],
            "chunk_index": row[3],
            "has_code": row[4],
            "content": row[5],
            "distance": float(row[6]),
        }
        for row in rows
    ]


def search_keyword(
    conn: psycopg.Connection,
    doc_id: str,
    query: str,
    top_k: int = 5,
    has_code: bool | None = None,
) -> list[dict]:
    """按 PostgreSQL 全文相关度检索 chunk，支持可选 has_code 元数据过滤"""
    conditions = ["doc_id = %s", "tsv @@ q.query"]
    params: list = [query, doc_id]

    if has_code is not None:
        conditions.append("has_code = %s")
        params.append(has_code)

    params.append(top_k)
    where_clause = " AND ".join(conditions)

    sql = f"""
        WITH q AS (
            SELECT websearch_to_tsquery(
                'simple', regexp_replace(%s, '[._/-]+', ' ', 'g')
            ) AS query
        )
        SELECT id, heading_path, section_index, chunk_index, has_code, content,
               ts_rank(tsv, q.query) AS score
        FROM doc_chunk, q
        WHERE {where_clause}
        ORDER BY score DESC, id ASC
        LIMIT %s
    """

    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    return [
        {
            "id": row[0],
            "heading_path": row[1],
            "section_index": row[2],
            "chunk_index": row[3],
            "has_code": row[4],
            "content": row[5],
            "score": float(row[6]),
        }
        for row in rows
    ]
