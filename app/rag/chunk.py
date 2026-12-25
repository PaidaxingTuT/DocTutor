import logging
import re

logger = logging.getLogger(__name__)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")
LIST_ITEM_RE = re.compile(r"^(\s*)([-*+]|\d+\.)\s+")
SENTENCE_END = ("。", "！", "？", "\n")
TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
OVERLAP_SEPARATOR = "\n\n"


def strip_frontmatter(md: str) -> tuple[str, bool]:
    """如果文档开头有 --- 包裹的 frontmatter，剥离并返回 (剩余正文, 是否剥离)"""
    lines = md.splitlines()
    if not lines or lines[0].strip() != "---":
        return md, False

    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return ("\n".join(lines[idx + 1 :]).lstrip("\n"), True)

    return md, False


def split_by_heading(md: str) -> list[tuple[str, str]]:
    """按标题切分 section，返回 [(heading_path, section_text)]"""
    sections: list[tuple[str, str]] = []
    heading_stack: list[tuple[int, str]] = []
    current_path = "(untitled)"
    current_lines: list[str] = []
    in_code = False

    for line in md.splitlines():
        stripped = line.strip()

        if stripped.startswith("```"):
            in_code = not in_code
            current_lines.append(line)
            continue

        # 只有不在代码块内，才检查是不是标题（避免代码注释里的 # 被误判）
        if not in_code:
            match = HEADING_RE.match(stripped)
            if match:
                if current_lines and "\n".join(current_lines).strip():
                    sections.append((current_path, "\n".join(current_lines).strip()))
                current_lines = []
                level = len(match.group(1))
                title = match.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
                current_path = " > ".join(t for _, t in heading_stack)
                current_lines.append(line)
                continue

        current_lines.append(line)

    if in_code:
        logger.warning("文档中存在未闭合的代码围栏，已按到文末处理")
    if current_lines and "\n".join(current_lines).strip():
        sections.append((current_path, "\n".join(current_lines).strip()))

    return sections


def parse_units(section_text: str) -> list[tuple[str, bool]]:
    """把一个 section 拆成若干个单元，每个单元返回 (单元文本, 是否为不可分单元)"""
    units: list[tuple[str, bool]] = []
    buf: list[str] = []
    in_code = False
    in_table = False
    in_list = False

    def flush_buf(is_atomic: bool) -> None:
        nonlocal buf
        if buf:
            text = "\n".join(buf).strip()
            if text:
                units.append((text, is_atomic))
            buf = []

    for line in section_text.splitlines():
        stripped = line.strip()

        if stripped.startswith("```"):
            if in_code:
                buf.append(line)
                flush_buf(True)
                in_code = False
            else:
                flush_buf(in_table or in_list)
                in_table = False
                in_list = False
                in_code = True
                buf.append(line)
            continue

        if in_code:
            buf.append(line)
            continue

        if stripped.startswith("|"):
            if not in_table:
                flush_buf(in_list)
                in_list = False
                in_table = True
            buf.append(line)
            continue

        if in_table:
            flush_buf(True)
            in_table = False

        if LIST_ITEM_RE.match(line):
            if not in_list:
                flush_buf(False)
                in_list = True
            buf.append(line)
            continue

        if in_list:
            if stripped == "":
                flush_buf(True)
                in_list = False
                continue
            if line.startswith((" ", "\t")):
                buf.append(line)
                continue
            flush_buf(True)
            in_list = False

        if stripped == "":
            flush_buf(False)
        else:
            buf.append(line)

    flush_buf(in_code or in_table or in_list)
    return units


def is_table_unit(text: str) -> bool:
    """判断一个单元是否为 Markdown 表格（parse_units 会把连续 | 行归成一个单元）"""
    lines = [line for line in text.splitlines() if line.strip()]
    return bool(lines) and all(line.strip().startswith("|") for line in lines)


def _is_table_separator(line: str) -> bool:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return bool(cells) and all(TABLE_SEPARATOR_CELL_RE.match(cell) for cell in cells)


def split_table_rows(text: str, max_len: int = 800) -> list[str]:
    """把超长表格按行分组：每组重新带上表头行和分隔行，数据行不拆开。

    单行加上表头仍超过 max_len 时整行成块，优先保证列语义完整，
    避免出现缺表头或半行的残片块。
    """
    lines = text.splitlines()
    if len(lines) >= 2 and _is_table_separator(lines[1]):
        header, rows = lines[:2], lines[2:]
    else:
        header, rows = lines[:1], lines[1:]
    if not rows:
        return [text]

    header_text = "\n".join(header)
    pieces: list[str] = []
    current_rows: list[str] = []
    current_len = len(header_text)

    def flush_rows() -> None:
        nonlocal current_rows, current_len
        if current_rows:
            pieces.append("\n".join(header + current_rows))
            current_rows = []
            current_len = len(header_text)

    for row in rows:
        row_cost = 1 + len(row)
        if current_rows and current_len + row_cost > max_len:
            flush_rows()
        current_rows.append(row)
        current_len += row_cost
    flush_rows()
    return pieces


def split_long_paragraph(text: str, max_len: int = 800) -> list[str]:
    """普通段落超过 max_len 时，按句末（。！？\\n）切分"""
    text = text.strip()
    if len(text) <= max_len:
        return [text] if text else []

    pieces: list[str] = []
    start = 0
    while start < len(text):
        remaining = len(text) - start
        if remaining <= max_len:
            tail = text[start:].strip()
            if tail:
                pieces.append(tail)
            break

        window = text[start : start + max_len]
        cut = max(window.rfind(ch) for ch in SENTENCE_END)
        if cut != -1:
            # 把句末标点留在前一块，避免标点跑到下一块开头
            end = start + cut + 1
        else:
            # 整个窗口没有句末符，只能硬切，保证循环一定前进
            end = start + max_len

        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        start = end

    return pieces


def pack_units(units: list[tuple[str, bool]], max_len: int = 800) -> list[str]:
    """把同一 section 内的 units 累加拼成 chunk，每块 <= max_len（不可分单元允许超长）"""
    chunks: list[str] = []
    cur = ""

    def flush() -> None:
        nonlocal cur
        if cur.strip():
            chunks.append(cur.strip())
        cur = ""

    for text, is_atomic in units:
        if is_atomic and is_table_unit(text) and len(text) > max_len:
            # 超长表格按行分组，续块重发表头与分隔行，避免整表超长或缺失列名
            flush()
            chunks.extend(split_table_rows(text, max_len=max_len))
            continue

        if not is_atomic and len(text) > max_len:
            sub_parts = split_long_paragraph(text, max_len)
        else:
            sub_parts = [text]

        for part in sub_parts:
            candidate = part if not cur else f"{cur}\n\n{part}"

            if len(candidate) <= max_len:
                cur = candidate
                continue

            flush()

            if len(part) > max_len:
                # 不可分单元（代码块/表格/列表）允许超长，但不能被切碎
                stripped = part.strip()
                if stripped:
                    chunks.append(stripped)
            else:
                cur = part

    flush()
    return chunks


def _overlap_cut_is_safe(text: str, start: int) -> bool:
    """判断从 start 截取的后缀是否保持 Markdown 结构完整。

    普通正文允许按字符截取；代码块、表格数据行、列表项内部不允许作为起点，
    否则续块开头会出现半个代码块、缺表头的半行表格或无头列表项。
    """
    if start <= 0:
        return True

    in_code = False
    in_table = False
    in_list = False
    pos = 0
    for line in text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        stripped = content.strip()
        line_end = pos + len(line)

        if pos <= start < line_end:
            if start == pos:
                if in_code or in_table:
                    return False
                if stripped.startswith("|"):
                    # 表格首行（表头）起点，后续会带完整表头和分隔行
                    return True
                if in_list:
                    return bool(LIST_ITEM_RE.match(content))
                return True

            if in_code or in_table or in_list:
                return False
            if stripped.startswith(("|", "```")):
                return False
            if LIST_ITEM_RE.match(content) or content.startswith((" ", "\t")):
                return False
            return True

        if stripped.startswith("```"):
            in_code = not in_code
            in_table = False
            in_list = False
        elif in_code:
            pass
        elif stripped.startswith("|"):
            in_table = True
            in_list = False
        else:
            in_table = False
            if LIST_ITEM_RE.match(content):
                in_list = True
            elif content.startswith((" ", "\t")):
                pass
            else:
                in_list = False
        pos = line_end
    return True


def add_overlap(chunks: list[dict], overlap: int = 100) -> list[dict]:
    """从第 2 块起，给每块头部拼上一块末尾 overlap 字符（不劈开原子单元）"""
    if overlap <= 0 or len(chunks) <= 1:
        return chunks

    # 先保存未加 overlap 前的原文，避免短块连续时旧内容滚雪球串块
    raw_texts = [c["text"] for c in chunks]

    for i in range(1, len(chunks)):
        prev_text = raw_texts[i - 1]
        tail = prev_text[-overlap:]
        # 如果末尾 overlap 刚好切在代码块里（奇数个 ```），跳过重叠以保住 AC-2
        if tail.count("```") % 2 != 0:
            continue
        cut = len(prev_text) - len(tail)
        if not _overlap_cut_is_safe(prev_text, cut):
            continue

        # 重叠与正文之间补空行，避免表头/正文直接粘在上一段末尾
        new_text = f"{tail}{OVERLAP_SEPARATOR}{chunks[i]['text']}"
        chunks[i]["text"] = new_text
        chunks[i]["char_count"] = len(new_text)
        chunks[i]["has_code"] = "```" in new_text

    return chunks


def build_chunks(md: str, max_len: int = 800, overlap: int = 100) -> list[dict]:
    """串联切块全流程，返回带完整元数据的 chunk 列表"""
    body, removed = strip_frontmatter(md)
    if removed:
        logger.info("已跳过文档开头的 frontmatter")

    if not body.strip():
        return []

    sections = split_by_heading(body)
    chunks: list[dict] = []
    chunk_id = 0

    for section_index, (heading_path, section_text) in enumerate(sections):
        units = parse_units(section_text)
        packed = pack_units(units, max_len=max_len)
        for chunk_index, text in enumerate(packed):
            chunks.append(
                {
                    "id": chunk_id,
                    "heading_path": heading_path,
                    "char_count": len(text),
                    "has_code": "```" in text,
                    "text": text,
                    "section_index": section_index,
                    "chunk_index": chunk_index,
                }
            )
            chunk_id += 1

    return add_overlap(chunks, overlap=overlap)
