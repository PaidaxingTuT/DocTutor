from abc import ABC, abstractmethod

from app.core.errors import AppError
from app.rag.parsers.schemas import ParsedDocument


class BaseParser(ABC):
    def parse(self, raw: bytes, filename: str) -> ParsedDocument:
        if not raw:
            raise AppError("上传文件为空", code="empty_document")
        document = self._parse(raw, filename)
        if not document.content.strip():
            raise AppError("文档没有可提取的正文", code="empty_document")
        return document

    @abstractmethod
    def _parse(self, raw: bytes, filename: str) -> ParsedDocument:
        ...
