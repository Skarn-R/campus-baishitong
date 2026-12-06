# -*- coding: utf-8 -*-
"""知识层：按标题层级切块并生成元数据。"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path
from typing import NotRequired, TypedDict

from kb.parse import ParsedPage


class DocMeta(TypedDict):
    """文档级元数据。"""

    doc_id: str
    doc_title: str
    dept: str | None
    effective_date: str | None
    audience: list[str]
    source_url: str | None
    status: NotRequired[str]
    superseded_by: NotRequired[str | None]


class Section(TypedDict):
    """按标题层级切出的章节片段。"""

    section_path: str
    page: int | None
    text: str


class ChunkMetadata(TypedDict):
    """知识块唯一格式，字段与需求文档 4.4 一致。"""

    chunk_id: str
    doc_id: str
    doc_title: str
    section_path: str
    page: int | None
    text: str
    dept: str | None
    effective_date: str | None
    status: str
    superseded_by: str | None
    audience: list[str]
    source_url: str | None
    updated_at: str


_HEADING_PATTERNS: list[tuple[int, re.Pattern[str]]] = [
    (1, re.compile(r"^第[一二三四五六七八九十百零]+[章篇]")),
    (2, re.compile(r"^第[一二三四五六七八九十百零]+节")),
    (3, re.compile(r"^[一二三四五六七八九十]+、")),
    (4, re.compile(r"^（[一二三四五六七八九十]+）")),
]


def build_doc_id(path: Path, content: bytes) -> str:
    """生成稳定的文档 ID。"""
    digest = hashlib.md5(content).digest()
    return hashlib.md5(path.name.encode("utf-8") + digest).hexdigest()[:12]


def build_chunk_id(doc_id: str, page: int | None, index: int) -> str:
    """生成稳定的块 ID。"""
    if not doc_id:
        raise ValueError("doc_id 不能为空")
    if index < 0:
        raise ValueError("index 不能为负")
    page_part = page if page is not None else 0
    return f"{doc_id}_p{page_part}_c{index:03d}"


def _heading_level(line: str) -> int | None:
    text = line.strip()
    if not text or len(text) > 32:
        return None
    if text[-1] in "。；，,.;":
        return None
    for level, pattern in _HEADING_PATTERNS:
        if pattern.match(text):
            return level
    return None


def split_sections(pages: list[ParsedPage]) -> list[Section]:
    """按标题层级切出章节，并尽量保留页码。"""
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    buffer: list[str] = []
    buffer_page: int | None = None
    buffer_path = ""

    def flush() -> None:
        nonlocal buffer, buffer_page
        text = "\n".join(buffer).strip()
        if text:
            sections.append(
                {"section_path": buffer_path, "page": buffer_page, "text": text}
            )
        buffer = []
        buffer_page = None

    for page in pages:
        page_no = page.get("page")
        for line in page.get("text", "").split("\n"):
            level = _heading_level(line)
            if level is not None:
                flush()
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, line.strip()))
                buffer_path = " > ".join(title for _, title in stack)
                buffer_page = page_no
                buffer.append(line.strip())
            else:
                if buffer_page is None:
                    buffer_page = page_no
                buffer.append(line)
        flush()
    return sections


def _split_units(text: str, chunk_size: int) -> list[str]:
    units: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if len(block) <= chunk_size:
            units.append(block)
            continue
        buffer = ""
        for sentence in re.split(r"(?<=[。！？；])", block):
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) > chunk_size:
                if buffer:
                    units.append(buffer)
                    buffer = ""
                for start in range(0, len(sentence), chunk_size):
                    units.append(sentence[start : start + chunk_size])
            elif buffer and len(buffer) + len(sentence) > chunk_size:
                units.append(buffer)
                buffer = sentence
            else:
                buffer += sentence
        if buffer:
            units.append(buffer)
    return units


def chunk_document(
    pages: list[ParsedPage],
    meta: DocMeta,
    chunk_size: int,
    overlap: int,
) -> list[ChunkMetadata]:
    """把一个文档切成带完整元数据的知识块。"""
    if chunk_size <= 0:
        raise ValueError("chunk_size 必须为正整数")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap 必须满足 0 <= overlap < chunk_size")

    chunks: list[ChunkMetadata] = []
    index = 0
    for section in split_sections(pages):
        buffer = ""
        for unit in _split_units(section["text"], chunk_size):
            if buffer and len(buffer) + 1 + len(unit) > chunk_size:
                text = buffer.strip()
                if len(text) >= 12:
                    chunks.append(
                        {
                            "chunk_id": build_chunk_id(meta["doc_id"], section["page"], index),
                            "doc_id": meta["doc_id"],
                            "doc_title": meta["doc_title"],
                            "section_path": section["section_path"],
                            "page": section["page"],
                            "text": text,
                            "dept": meta["dept"],
                            "effective_date": meta["effective_date"],
                            "status": meta.get("status", "有效"),
                            "superseded_by": meta.get("superseded_by"),
                            "audience": meta["audience"],
                            "source_url": meta["source_url"],
                            "updated_at": date.today().isoformat(),
                        }
                    )
                    index += 1
                tail = buffer[-overlap:] if overlap else ""
                buffer = (tail + "\n" + unit).strip()
            else:
                buffer = (buffer + "\n" + unit).strip() if buffer else unit
        if buffer.strip() and len(buffer.strip()) >= 12:
            chunks.append(
                {
                    "chunk_id": build_chunk_id(meta["doc_id"], section["page"], index),
                    "doc_id": meta["doc_id"],
                    "doc_title": meta["doc_title"],
                    "section_path": section["section_path"],
                    "page": section["page"],
                    "text": buffer.strip(),
                    "dept": meta["dept"],
                    "effective_date": meta["effective_date"],
                    "status": "有效",
                    "superseded_by": None,
                    "audience": meta["audience"],
                    "source_url": meta["source_url"],
                    "updated_at": date.today().isoformat(),
                }
            )
            index += 1
    return chunks
