"""按章节、条款和表格行切块，记录每段文本的位置。"""
from __future__ import annotations

import re
from dataclasses import dataclass

from kb.structure import Block, article_number


@dataclass(frozen=True)
class SourceSpan:
    block: int
    start: int
    end: int


@dataclass(frozen=True)
class StructuredChunk:
    text: str
    section: str
    article: str | None
    page_start: int | None
    page_end: int | None
    spans: list[SourceSpan]


def build_chunk_id(processing_id: str, page: int | None, index: int) -> str:
    """由处理版本、页码和顺序生成稳定的块 ID。"""
    if not processing_id:
        raise ValueError("处理版本 ID 不能为空")
    if index < 0:
        raise ValueError("index 不能为负")
    return f"{processing_id}_p{page if page is not None else 0}_c{index:03d}"


def split_blocks(blocks: list[Block], target: int, maximum: int, overlap: int) -> list[StructuredChunk]:
    if not 0 <= overlap < target <= maximum:
        raise ValueError("知识块长度配置无效")
    result: list[StructuredChunk] = []
    headings: list[tuple[int, str]] = []
    article = None
    spans: list[SourceSpan] = []
    size = 0

    def flush() -> None:
        nonlocal spans, size
        if spans:
            pages = [page for s in spans if (page := blocks[s.block].page) is not None]
            text = "\n".join(blocks[s.block].text[s.start:s.end] for s in spans)
            result.append(StructuredChunk(
                text, " > ".join(title for _, title in headings), article,
                min(pages) if pages else None, max(pages) if pages else None, spans,
            ))
        spans, size = [], 0

    for index, block in enumerate(blocks):
        if block.kind == "heading":
            flush()
            while headings and headings[-1][0] >= block.level:
                headings.pop()
            headings.append((block.level, block.text))
            article = None
        elif block.kind == "article":
            flush()
            article = article_number(block.text)
        elif block.kind == "table":
            flush()
        if len(block.text) > maximum:
            flush()
            start = 0
            while start < len(block.text):
                end = min(start + maximum, len(block.text))
                if end < len(block.text):
                    boundary = list(re.finditer(r"[。！？；\n]", block.text[start + target:end]))
                    if boundary:
                        end = start + target + boundary[-1].end()
                spans = [SourceSpan(index, start, end)]
                flush()
                if end == len(block.text):
                    break
                start = end - overlap
            continue
        if spans and size + 1 + len(block.text) > target:
            flush()
        size += bool(spans) + len(block.text)
        spans.append(SourceSpan(index, 0, len(block.text)))
        if block.kind == "table":
            flush()
    flush()
    return result
