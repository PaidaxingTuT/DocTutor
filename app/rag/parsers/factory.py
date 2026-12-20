from pathlib import Path
from typing import ClassVar

from app.core.errors import AppError
from app.rag.parsers.base import BaseParser
from app.rag.parsers.markdown import MarkdownParser
from app.rag.parsers.markitdown import MarkItDownParser
from app.rag.parsers.pdf import PDFParser
from app.rag.parsers.text import TextParser


class ParserFactory:
    """按最后一个扩展名选择解析策略，每次上传使用独立实例。"""

    _registry: ClassVar[dict[str, type[BaseParser]]] = {
        ".md": MarkdownParser,
        ".markdown": MarkdownParser,
        ".txt": TextParser,
        ".docx": MarkItDownParser,
        ".xlsx": MarkItDownParser,
        ".html": MarkItDownParser,
        ".htm": MarkItDownParser,
        ".pdf": PDFParser,
    }

    @classmethod
    def create(cls, filename: str) -> BaseParser:
        parser_class = cls._registry.get(Path(filename).suffix.lower())
        if parser_class is None:
            raise AppError("不支持的文件格式", code="unsupported_file_type", status_code=415)
        return parser_class()
