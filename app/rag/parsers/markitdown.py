from io import BytesIO
from pathlib import Path

from app.core.errors import AppError
from app.rag.parsers.base import BaseParser
from app.rag.parsers.schemas import ParsedDocument


class MarkItDownParser(BaseParser):
    def _parse(self, raw: bytes, filename: str) -> ParsedDocument:
        from markitdown import MarkItDown, StreamInfo
        from markitdown.converters import DocxConverter, HtmlConverter, XlsxConverter

        suffix = Path(filename).suffix.lower()
        source_type = "html" if suffix == ".htm" else suffix[1:]
        converters = {
            "docx": DocxConverter,
            "xlsx": XlsxConverter,
            "html": HtmlConverter,
        }

        converter = MarkItDown(enable_builtins=False, enable_plugins=False)
        converter.register_converter(converters[source_type]())
        try:
            result = converter.convert_stream(
                BytesIO(raw),
                stream_info=StreamInfo(extension=suffix, filename=filename),
                escape_underscores=False,  # 保留 ef_search 等标识符
            )
        except Exception as exc:
            raise AppError("文档损坏或无法解析", code="invalid_document") from exc

        content = result.markdown
        # 空工作簿也会生成表头和空表格线，需要单独判断
        if source_type == "xlsx" and not any(
            line.startswith("|") and line.strip("| ") for line in content.splitlines()
        ):
            raise AppError("工作簿没有可提取的单元格", code="empty_document")
        return ParsedDocument(content, filename, source_type, "markitdown")
