from app.rag.parsers.text import TextParser


class MarkdownParser(TextParser):
    """保留原始 Markdown 结构，标题与代码围栏交给切块器处理。"""

    source_type = "markdown"
