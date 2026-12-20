from pathlib import Path

from app.rag.chunk import build_chunks
from app.rag.store import get_connection, init_db, insert_chunks, search_vector


def main() -> None:
    sample_path = Path(__file__).resolve().parents[3] / "案例" / "01" / "sample.md"
    raw = sample_path.read_text(encoding="utf-8")
    chunks = build_chunks(raw)
    print(f"切块完成: {len(chunks)} 块")

    with get_connection() as conn:
        init_db(conn)
        inserted = insert_chunks(conn, "pgvector-guide", chunks)
        print(f"入库完成: {inserted} 条记录\n")

        queries = [
            ("怎么给 pgvector 建索引？", None),
            ("怎么给 pgvector 建索引？", True),
            ("中文分词怎么配置？", None),
        ]
        for q, has_code in queries:
            tag = "全部" if has_code is None else f"has_code={has_code}"
            print(f"=== 查询: {q} ({tag}) ===")
            hits = search_vector(conn, "pgvector-guide", q, top_k=3, has_code=has_code)
            for h in hits:
                preview = h["content"].replace("\n", " ")[:60]
                code_flag = "含代码" if h["has_code"] else "无代码"
                print(f"  [dist={h['distance']:.4f} | {code_flag}] {h['heading_path']} -> {preview}...")
            print()


if __name__ == "__main__":
    main()
