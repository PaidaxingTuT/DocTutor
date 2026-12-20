from dataclasses import dataclass, field


@dataclass(frozen=True)
class ParsedDocument:
    """统一的切块输入，直接提交的 Markdown 没有原始文件名。"""

    content: str
    filename: str | None
    source_type: str
    parser_name: str
    metadata: dict[str, str | int] = field(default_factory=dict)
