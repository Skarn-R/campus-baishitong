# -*- coding: utf-8 -*-
"""知识层：文本清洗。"""
from __future__ import annotations

import re

from kb.parse import ParsedPage

_re_page_number = re.compile(r"^\s*[-—]?\s*\d{1,3}\s*[-—]?\s*$")
_re_note_line = re.compile(r"^【.*】$")
_re_space = re.compile(r"[ \t　]+")


def clean_text(text: str) -> str:
    """清洗单页文本：去页码行、装饰行与多余空白。"""
    if not isinstance(text, str):
        raise TypeError("text 必须是字符串")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = _re_space.sub(" ", raw_line).strip()
        if not line:
            lines.append("")
            continue
        if _re_page_number.fullmatch(line):
            continue
        if _re_note_line.fullmatch(line):
            continue
        lines.append(line)
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def clean_pages(pages: list[ParsedPage]) -> list[ParsedPage]:
    """逐页清洗并保留页码。"""
    return [{"page": page.get("page"), "text": clean_text(page.get("text", ""))} for page in pages]
