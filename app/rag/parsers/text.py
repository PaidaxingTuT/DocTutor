from app.core.errors import AppError
from app.rag.parsers.base import BaseParser
from app.rag.parsers.schemas import ParsedDocument


class TextParser(BaseParser):
    source_type = "txt"

    def _parse(self, raw: bytes, filename: str) -> ParsedDocument:
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise AppError(
                "请使用 UTF-8 编码的文本文件", code="invalid_encoding"
            ) from exc
        return ParsedDocument(content, filename, self.source_type, self.source_type)
