from pathlib import PureWindowsPath
from typing import Annotated

from fastapi import APIRouter, Form, UploadFile
from pgvector.psycopg import register_vector
from pydantic import BaseModel, Field

from app.rag import service
from app.rag.fusion import rrf_fuse
from app.rag.parsers import ParsedDocument, ParserFactory
from app.rag.rerank import rerank_hits
from app.rag.store import get_connection, search_keyword, search_vector

router = APIRouter(prefix="/rag", tags=["rag"])


class IngestRequest(BaseModel):
    doc_id: str = Field(..., min_length=1, description="文档唯一标识")
    content: str = Field(..., min_length=1, description="Markdown 正文")
    max_len: int = Field(default=800, ge=100, le=4000)
    overlap: int = Field(default=100, ge=0, le=500)


class IngestResponse(BaseModel):
    doc_id: str
    chunks_inserted: int


class FileIngestResponse(IngestResponse):
    filename: str
    source_type: str
    parser_name: str
    metadata: dict[str, str | int]


class SearchRequest(BaseModel):
    doc_id: str = Field(..., min_length=1)
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    has_code: bool | None = None


class HybridSearchRequest(SearchRequest):
    candidate_k: int = Field(default=20, ge=1, le=100)
    rrf_k: int = Field(default=60, ge=1, le=1000)
    rerank: bool = False
    rerank_candidate_k: int = Field(default=10, ge=1, le=50)


class SearchHit(BaseModel):
    id: int
    heading_path: str
    section_index: int
    chunk_index: int
    has_code: bool
    content: str
    distance: float


class SearchResponse(BaseModel):
    doc_id: str
    query: str
    hits: list[SearchHit]


class KeywordSearchHit(BaseModel):
    id: int
    heading_path: str
    section_index: int
    chunk_index: int
    has_code: bool
    content: str
    score: float


class KeywordSearchResponse(BaseModel):
    doc_id: str
    query: str
    hits: list[KeywordSearchHit]


class HybridSearchHit(BaseModel):
    id: int
    heading_path: str
    section_index: int
    chunk_index: int
    has_code: bool
    content: str
    rrf_score: float
    vector_rank: int | None
    keyword_rank: int | None
    rerank_score: float | None = None
    rerank_rank: int | None = None


class HybridSearchResponse(BaseModel):
    doc_id: str
    query: str
    hits: list[HybridSearchHit]


# 注意：底层 psycopg 和 OpenAI 客户端是同步阻塞调用，
# 路由用 def（而非 async def），让 FastAPI 自动放进线程池，避免阻塞事件循环。
@router.post("/ingest", response_model=IngestResponse)
def ingest_document(req: IngestRequest) -> IngestResponse:
    document = ParsedDocument(req.content, None, "markdown", "markdown")
    count = service.ingest_document(req.doc_id, document, max_len=req.max_len, overlap=req.overlap)
    return IngestResponse(doc_id=req.doc_id, chunks_inserted=count)


@router.post("/ingest/file", response_model=FileIngestResponse)
def ingest_file(
    file: UploadFile,
    doc_id: Annotated[str, Form(min_length=1, pattern=r"\S")],
    max_len: Annotated[int, Form(ge=100, le=4000)] = 800,
    overlap: Annotated[int, Form(ge=0, le=500)] = 100,
) -> FileIngestResponse:
    """上传 Markdown、TXT、DOCX、XLSX、HTML 或文本型 PDF，同一 doc_id 重新入库会覆盖旧内容。"""
    filename = PureWindowsPath(file.filename or "").name
    parser = ParserFactory.create(filename)
    document = parser.parse(file.file.read(), filename)
    count = service.ingest_document(doc_id, document, max_len=max_len, overlap=overlap)
    return FileIngestResponse(
        doc_id=doc_id,
        chunks_inserted=count,
        filename=filename,
        source_type=document.source_type,
        parser_name=document.parser_name,
        metadata=document.metadata,
    )


@router.post("/search", response_model=SearchResponse)
def search_document(req: SearchRequest) -> SearchResponse:
    with get_connection() as conn:
        register_vector(conn)
        hits = search_vector(
            conn,
            req.doc_id,
            req.query,
            top_k=req.top_k,
            has_code=req.has_code,
        )

    return SearchResponse(
        doc_id=req.doc_id,
        query=req.query,
        hits=[SearchHit(**h) for h in hits],
    )


@router.post("/search/keyword", response_model=KeywordSearchResponse)
def search_keyword_document(req: SearchRequest) -> KeywordSearchResponse:
    """使用 PostgreSQL 全文检索，按词项命中与相关度返回 chunk。"""
    with get_connection() as conn:
        hits = search_keyword(
            conn,
            req.doc_id,
            req.query,
            top_k=req.top_k,
            has_code=req.has_code,
        )

    return KeywordSearchResponse(
        doc_id=req.doc_id,
        query=req.query,
        hits=[KeywordSearchHit(**h) for h in hits],
    )


@router.post("/search/hybrid", response_model=HybridSearchResponse)
def search_hybrid_document(req: HybridSearchRequest) -> HybridSearchResponse:
    """同时执行向量检索和关键词检索，按 RRF 融合，可选调用重排模型。"""
    with get_connection() as conn:
        register_vector(conn)
        vector_hits = search_vector(
            conn,
            req.doc_id,
            req.query,
            top_k=req.candidate_k,
            has_code=req.has_code,
        )
        keyword_hits = search_keyword(
            conn,
            req.doc_id,
            req.query,
            top_k=req.candidate_k,
            has_code=req.has_code,
        )

    hits = rrf_fuse(
        vector_hits,
        keyword_hits,
        top_k=req.rerank_candidate_k if req.rerank else req.top_k,
        k=req.rrf_k,
    )
    if req.rerank:
        hits = rerank_hits(req.query, hits)[: req.top_k]
    return HybridSearchResponse(
        doc_id=req.doc_id,
        query=req.query,
        hits=[HybridSearchHit(**h) for h in hits],
    )
