"""提取文档结构和来源位置，保留正文中的数字及制度条件。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from kb.parse import read_text

BlockKind = Literal["heading", "article", "paragraph", "table"]
_NUMBER = r"[零〇一二三四五六七八九十百0-9]+"
_ARTICLE = re.compile(rf"^第{_NUMBER}条")
_HEADINGS = (
    re.compile(rf"^第{_NUMBER}[章篇]"), re.compile(rf"^第{_NUMBER}节"),
    re.compile(rf"^{_NUMBER}、"), re.compile(r"^【[^】]+】$"),
)


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    text: str
    page: int | None = None
    level: int = 0


@dataclass(frozen=True)
class ParsedDocument:
    blocks: list[Block]
    pages: int | None
    warnings: list[str]


def _plain(text: str, page: int | None = None) -> list[Block]:
    blocks = []
    pending: list[str] = []

    def flush() -> None:
        if pending:
            blocks.append(Block("paragraph", "\n".join(pending), page))
            pending.clear()

    for raw in text.splitlines():
        line = raw.strip()
        level = next((i for i, pattern in enumerate(_HEADINGS, 1)
                      if pattern.match(line) and len(line) <= 50), 0)
        if level or _ARTICLE.match(line):
            flush()
            blocks.append(Block("heading" if level else "article", line, page, level))
        elif line:
            pending.append(line)
        else:
            flush()
    flush()
    return blocks


def _table(rows: list[list[str | None]], page: int | None = None) -> list[Block]:
    cells = [[(cell or "").strip().replace("\n", " ") for cell in row] for row in rows]
    cells = [row for row in cells if any(row)]
    if not cells:
        return []
    header = " | ".join(cells[0])
    blocks = [Block("table", header, page)]
    for row in cells[1:]:
        blocks.append(Block("table", header + "\n" + " | ".join(row), page))
    return blocks


def _docx(path: Path) -> ParsedDocument:
    from docx import Document
    from docx.table import Table

    blocks: list[Block] = []
    for item in Document(path).iter_inner_content():
        if isinstance(item, Table):
            blocks.extend(_table([[cell.text for cell in row.cells] for row in item.rows]))
        elif item.text.strip():
            style = item.style.name if item.style else ""
            heading = re.fullmatch(r"Heading (\d+)", style)
            if heading:
                blocks.append(Block("heading", item.text.strip(), level=int(heading[1])))
            else:
                blocks.extend(_plain(item.text))
    return ParsedDocument(blocks, None, [])


def _pdf(path: Path) -> ParsedDocument:
    import pymupdf

    blocks: list[Block] = []
    warnings: list[str] = []
    with pymupdf.open(path) as document:
        pages = len(document)
        for number, page in enumerate(document, 1):
            tables = page.find_tables().tables
            positioned = [(table.bbox[:2][::-1], _table(table.extract(), number)) for table in tables]
            table_rects = [pymupdf.Rect(table.bbox) for table in tables]
            for item in page.get_text("blocks", sort=True):
                x0, y0, x1, y1, body, _, kind = item
                rect = pymupdf.Rect(x0, y0, x1, y1)
                if kind == 0 and not any((rect & area).get_area() >= .95 * rect.get_area()
                                         for area in table_rects):
                    positioned.append(((y0, x0), _plain(body, number)))
            page_blocks = [block for _, group in sorted(positioned, key=lambda item: item[0]) for block in group]
            if not page_blocks:
                warnings.append(f"第 {number} 页未提取到文字，请核对是否为扫描页或空白页")
            blocks.extend(page_blocks)
    return ParsedDocument(blocks, pages, warnings)


def _markdown(text: str) -> ParsedDocument:
    from markdown_it import MarkdownIt

    blocks: list[Block] = []
    rows: list[list[str | None]] | None = None
    row: list[str | None] = []
    level = 0
    for token in MarkdownIt("commonmark", {"html": False}).enable("table").parse(text):
        if token.type == "heading_open":
            level = int(token.tag[1:])
        elif token.type == "table_open":
            rows = []
        elif token.type == "tr_open":
            row = []
        elif token.type == "inline":
            if rows is not None:
                row.append(token.content)
            elif level:
                blocks.append(Block("heading", token.content, level=level))
                level = 0
            else:
                blocks.extend(_plain(token.content))
        elif token.type == "tr_close" and rows is not None:
            rows.append(row)
        elif token.type == "table_close" and rows is not None:
            blocks.extend(_table(rows))
            rows = None
        elif token.type in {"fence", "code_block"}:
            blocks.extend(_plain(token.content))
    return ParsedDocument(blocks, None, [])


def parse_structure(path: Path) -> ParsedDocument:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _pdf(path)
    if suffix == ".docx":
        return _docx(path)
    text = read_text(path)
    return _markdown(text) if suffix == ".md" else ParsedDocument(_plain(text), None, [])


def article_number(text: str) -> str | None:
    match = _ARTICLE.match(text)
    return match[0] if match else None
