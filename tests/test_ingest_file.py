from io import BytesIO
from unittest.mock import MagicMock

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas

from app.main import app
from app.rag import service

client = TestClient(app)


def make_docx() -> bytes:
    output = BytesIO()
    doc = Document()
    doc.add_heading("索引原理", level=1)
    doc.add_paragraph("分层图检索")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "参数"
    table.cell(1, 0).text = "ef_search"
    doc.save(output)
    return output.getvalue()


def make_xlsx(*, empty=False) -> bytes:
    output = BytesIO()
    book = Workbook()
    book.active.title = "参数说明"
    if not empty:
        book.active.append(["索引", "参数"])
        book.active.append(["HNSW", "ef_search"])
    book.save(output)
    return output.getvalue()


def make_pdf() -> bytes:
    output = BytesIO()
    pdf = Canvas(output)
    for text in ("HNSW", "IVFFlat"):
        pdf.drawString(40, 700, text)
        pdf.showPage()
    pdf.save()
    return output.getvalue()


def make_blank_pdf(*, encrypted=False) -> bytes:
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    if encrypted:
        writer.encrypt("test")
    writer.write(output)
    return output.getvalue()


def upload(filename, raw, **fields):
    return client.post(
        "/rag/ingest/file",
        data={"doc_id": "demo", **fields},
        files={"file": (filename, raw, "application/octet-stream")},
    )


@pytest.fixture
def database(monkeypatch):
    connection = MagicMock()
    monkeypatch.setattr(service, "get_connection", connection)
    monkeypatch.setattr(service, "init_db", MagicMock())
    insert = MagicMock(side_effect=lambda conn, doc_id, chunks: len(chunks))
    monkeypatch.setattr(service, "insert_chunks", insert)
    return connection


@pytest.mark.parametrize(
    ("filename", "build", "source", "parser", "expected"),
    [
        (
            "教材.md",
            lambda: "# 概念\n\n检索".encode(),
            "markdown",
            "markdown",
            ["# 概念", "检索"],
        ),
        ("教材.txt", lambda: "文本内容".encode(), "txt", "txt", ["文本内容"]),
        (
            "教材.docx",
            make_docx,
            "docx",
            "markitdown",
            ["# 索引原理", "分层图检索", "| ef_search"],
        ),
        (
            "教材.xlsx",
            make_xlsx,
            "xlsx",
            "markitdown",
            ["## 参数说明", "| HNSW | ef_search |"],
        ),
        (
            "教材.htm",
            lambda: "<h1>概念</h1><p>检索</p>".encode(),
            "html",
            "markitdown",
            ["# 概念", "检索"],
        ),
        ("教材.PDF", make_pdf, "pdf", "pypdf", ["HNSW", "IVFFlat"]),
    ],
)
def test_file_ingest_converts_and_chunks(
    database, filename, build, source, parser, expected
):
    response = upload("../资料/" + filename, build())
    assert response.status_code == 200, response.text
    _, doc_id, chunks = service.insert_chunks.call_args.args
    assert doc_id == "demo"
    assert response.json() == {
        "doc_id": doc_id,
        "chunks_inserted": len(chunks),
        "filename": filename,
        "source_type": source,
        "parser_name": parser,
        "metadata": {"page_count": 2} if source == "pdf" else {},
    }
    assert all(c["source_type"] == source and c["filename"] == filename for c in chunks)
    content = "\n".join(c["text"] for c in chunks)
    for fragment in expected:
        assert fragment in content


def test_upload_uses_chunk_options(database):
    response = upload("a.txt", b"a" * 200, max_len=100, overlap=0)
    assert response.status_code == 200
    assert response.json()["chunks_inserted"] == 2


@pytest.mark.parametrize(
    ("filename", "build", "status", "code"),
    [
        ("a.zip", lambda: b"unknown", 415, "unsupported_file_type"),
        ("a.md", lambda: b"", 400, "empty_document"),
        ("a.md", lambda: b"---\ntitle: demo\n---\n", 400, "empty_document"),
        ("a.txt", lambda: b"  \n", 400, "empty_document"),
        ("a.txt", lambda: b"\xff", 400, "invalid_encoding"),
        ("a.docx", lambda: b"not a document", 400, "invalid_document"),
        ("a.xlsx", make_docx, 400, "invalid_document"),
        ("a.xlsx", lambda: make_xlsx(empty=True), 400, "empty_document"),
        (
            "a.html",
            lambda: b"<html><script>foo()</script></html>",
            400,
            "empty_document",
        ),
        ("a.pdf", lambda: b"%PDF-1.4\nbroken", 400, "invalid_document"),
        ("a.pdf", make_blank_pdf, 400, "pdf_no_text"),
        ("a.pdf", lambda: make_blank_pdf(encrypted=True), 400, "encrypted_pdf"),
    ],
)
def test_invalid_file_never_reaches_storage(database, filename, build, status, code):
    response = upload(filename, build())
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    database.assert_not_called()


@pytest.mark.parametrize(
    "fields", [{"doc_id": "  "}, {"max_len": 99}, {"overlap": 501}]
)
def test_invalid_form_returns_422(database, fields):
    assert upload("a.txt", b"body", **fields).status_code == 422
    database.assert_not_called()
