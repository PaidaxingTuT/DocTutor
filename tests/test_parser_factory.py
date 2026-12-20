import pytest

from app.core.errors import AppError
from app.rag.parsers import ParserFactory
from app.rag.parsers.markdown import MarkdownParser
from app.rag.parsers.markitdown import MarkItDownParser
from app.rag.parsers.pdf import PDFParser
from app.rag.parsers.text import TextParser


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("课程.md", MarkdownParser),
        ("课程.MarkDown", MarkdownParser),
        ("课程.TXT", TextParser),
        ("课程.docx", MarkItDownParser),
        ("课程.xlsx", MarkItDownParser),
        ("课程.HTML", MarkItDownParser),
        ("课程.htm", MarkItDownParser),
        ("课程.v2.PDF", PDFParser),
    ],
)
def test_create_selects_parser_by_last_extension(filename, expected):
    assert type(ParserFactory.create(filename)) is expected


@pytest.mark.parametrize("filename", ["课程", "课程.md.exe", "课程.doc", ".pdf"])
def test_create_rejects_unknown_format(filename):
    with pytest.raises(AppError) as error:
        ParserFactory.create(filename)
    assert error.value.status_code == 415
    assert error.value.code == "unsupported_file_type"


def test_markdown_preserves_fences_and_removes_bom():
    content = "# 示例\n\n```python\n# 注释\nprint(42)\n```\n"
    result = ParserFactory.create("demo.md").parse(
        content.encode("utf-8-sig"), "demo.md"
    )
    assert result.content == content
    assert result.source_type == "markdown"
