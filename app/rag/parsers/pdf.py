from io import BytesIO

from pypdf import PdfReader

from app.core.errors import AppError
from app.rag.parsers.base import BaseParser
from app.rag.parsers.schemas import ParsedDocument


class PDFParser(BaseParser):
    def _parse(self, raw: bytes, filename: str) -> ParsedDocument:
        try:
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted:
                raise AppError("请先解除 PDF 加密再上传", code="encrypted_pdf")
            pages = [page.extract_text().strip() for page in reader.pages]
        except AppError:
            raise
        except Exception as exc:
            raise AppError("PDF 损坏或无法解析", code="invalid_document") from exc

        content = "\n\n".join(page for page in pages if page)
        if not content:
            raise AppError("PDF 没有可提取的文字，扫描件请先进行 OCR", code="pdf_no_text")
        return ParsedDocument(content, filename, "pdf", "pypdf", {"page_count": len(pages)})
