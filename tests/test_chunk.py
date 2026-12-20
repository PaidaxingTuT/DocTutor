from pathlib import Path

from app.rag.chunk import (
    build_chunks,
    parse_units,
    split_by_heading,
    split_long_paragraph,
    strip_frontmatter,
)


def test_strip_frontmatter():
    md = "---\ntitle: Demo\n---\n\n# 标题\n正文"
    body, removed = strip_frontmatter(md)
    assert removed is True
    assert body.startswith("# 标题")

    # 未闭合的 --- 不应误剥离
    unclosed = "---\ntitle: Demo\n正文"
    body2, removed2 = strip_frontmatter(unclosed)
    assert removed2 is False
    assert body2 == unclosed


def test_empty_or_frontmatter_only():
    assert build_chunks("") == []
    assert build_chunks("   \n\n  ") == []
    assert build_chunks("---\ntitle: only\n---\n") == []


def test_untitled_document():
    chunks = build_chunks("这是一段没有标题的正文。\n\n这是第二段。")
    assert len(chunks) == 1
    assert chunks[0]["heading_path"] == "(untitled)"
    assert chunks[0]["has_code"] is False


def test_heading_stack_and_code_comment():
    md = (
        "# 一级\n\n"
        "介绍\n\n"
        "## 二级\n\n"
        "```python\n"
        "# 这是代码注释，不是标题\n"
        "x = 1\n"
        "```\n\n"
        "#### 四级跳级\n\n"
        "内容\n"
    )
    sections = split_by_heading(md)
    paths = [p for p, _ in sections]
    assert paths == ["一级", "一级 > 二级", "一级 > 二级 > 四级跳级"]


def test_split_long_paragraph_sentence_and_fallback():
    # 含句末符的长段：应在句号处断开，每块 <= 800
    para = ("这是一句长度刚好二十个字的中文测试句子。" * 60)  # 1200 字
    pieces = split_long_paragraph(para, max_len=800)
    assert len(pieces) == 2
    assert all(len(p) <= 800 for p in pieces)
    assert pieces[0].endswith("。")

    # 无任何标点的长串：应硬切兜底，不死循环
    raw = "a" * 1000
    pieces2 = split_long_paragraph(raw, max_len=800)
    assert [len(p) for p in pieces2] == [800, 200]


def test_long_code_block_not_split():
    code_body = "\n".join(f"print({i})" for i in range(120))  # > 900 字
    md = f"# 代码示例\n\n```python\n{code_body}\n```\n"
    chunks = build_chunks(md, max_len=800, overlap=100)
    code_chunks = [c for c in chunks if c["has_code"]]
    assert len(code_chunks) == 1
    assert code_chunks[0]["char_count"] > 800
    assert code_chunks[0]["text"].count("```") == 2


def test_table_and_list_are_atomic():
    md = "| a | b |\n|---|---|\n| 1 | 2 |\n\n- item 1\n  continued\n- item 2\n"
    units = parse_units(md)
    assert len(units) == 2
    assert units[0][1] is True
    assert units[1][1] is True


def test_overlap_skips_broken_code_fence():
    # 块 0 结尾是一个很长的代码块，末尾 100 字里只含 1 个闭合 ```
    long_code = "```python\n" + ("x = 1234567890\n" * 20) + "```"
    md = f"# 第一节\n\n{long_code}\n\n# 第二节\n\n普通正文内容。"
    chunks = build_chunks(md, max_len=800, overlap=100)
    assert len(chunks) == 2
    # 块 1 不能出现奇数个 ```（AC-2）
    for c in chunks:
        assert c["text"].count("```") % 2 == 0


def test_sample_md_acceptance():
    sample_path = Path(__file__).resolve().parents[3] / "案例" / "01" / "sample.md"
    if not sample_path.exists():
        return

    chunks = build_chunks(sample_path.read_text(encoding="utf-8"))
    assert len(chunks) > 0
    # AC-1: 单块上限（代码块超长除外）
    assert all(c["char_count"] <= 900 or c["has_code"] for c in chunks)
    # AC-2: 没有半个代码块
    assert all(c["text"].count("```") % 2 == 0 for c in chunks)
    # AC-3: 每块都有标题路径
    assert all(c["heading_path"] for c in chunks)
    # AC-4: 重叠生效（第二块起）
    assert chunks[1]["text"][:100] == chunks[0]["text"][-100:]
