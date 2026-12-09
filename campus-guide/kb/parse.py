# -*- coding: utf-8 -*-
"""知识层：文档解析。"""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict


class ParsedPage(TypedDict):
    """单页解析结果。"""

    page: int | None
    text: str


SUPPORTED_SUFFIXES: tuple[str, ...] = (".pdf", ".docx", ".txt", ".md")


def parse_document(path: Path) -> list[ParsedPage]:
    """按扩展名解析文档为按页文本。"""
    if not path.exists():
        raise FileNotFoundError(f"文件不存在：{path}")
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md"):
        return parse_text(path)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix == ".pdf":
        return parse_pdf(path)
    raise ValueError(f"不支持的扩展名：{suffix}")


def parse_text(path: Path) -> list[ParsedPage]:
    """解析纯文本或 Markdown。"""
    for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            text = path.read_text(encoding=encoding)
            return [{"page": None, "text": text}]
        except UnicodeDecodeError:
            continue
    raise RuntimeError(f"无法识别文本编码：{path.name}")


def parse_docx(path: Path) -> list[ParsedPage]:
    """解析 Word，段落与表格合并为单页文本。"""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("解析 docx 需要 python-docx，请先 pip install python-docx") from exc
    try:
        document = Document(path)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"docx 解析失败：{path.name}") from exc
    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)
    for index, table in enumerate(document.tables, 1):
        rows: list[str] = []
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            parts.append(f"表格{index}：\n" + "\n".join(rows))
    text = "\n\n".join(parts)
    if len(text.strip()) < 20:
        raise RuntimeError(f"docx 没有可提取文字：{path.name}")
    return [{"page": None, "text": text}]


def parse_pdf(path: Path) -> list[ParsedPage]:
    """解析 PDF，逐页保留页码。"""
    try:
        import pymupdf as _pdf_lib  # PyMuPDF >= 2.x
    except ImportError:
        try:
            import fitz as _pdf_lib  # type: ignore[no-redef]  # PyMuPDF 1.x
        except ImportError as exc:
            raise RuntimeError("解析 PDF 需要 PyMuPDF，请先 pip install pymupdf") from exc
    try:
        with _pdf_lib.open(path) as document:
            pages = [
                {"page": index, "text": page.get_text("text")}
                for index, page in enumerate(document, 1)
            ]
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"PDF 解析失败：{path.name}") from exc
    if not any(page["text"].strip() for page in pages):
        raise RuntimeError(f"PDF 没有文字层，可能需要 OCR：{path.name}")
    return pages
