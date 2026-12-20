from app.core.errors import AppError
from app.rag.chunk import build_chunks
from app.rag.parsers import ParsedDocument
from app.rag.store import get_connection, init_db, insert_chunks


def ingest_document(
    doc_id: str,
    document: ParsedDocument,
    *,
    max_len: int,
    overlap: int,
) -> int:
    """两种入口共用切块与写入流程，得到有效切块后才连接数据库。"""
    chunks = build_chunks(document.content, max_len=max_len, overlap=overlap)
    if not chunks:
        raise AppError("文档内容为空，无法生成切块", code="empty_document")

    for chunk in chunks:
        chunk["source_type"] = document.source_type
        chunk["filename"] = document.filename

    with get_connection() as conn:
        init_db(conn)
        return insert_chunks(conn, doc_id, chunks)
