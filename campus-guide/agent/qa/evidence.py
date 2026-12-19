# -*- coding: utf-8 -*-
"""证据簿：保存本轮工具检索到的知识块，并分配全轮唯一编号。"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

SNIPPET_CHARS = 500


class EvidenceBook:
    """编号只来自本轮工具结果，历史回答因此无法成为证据。"""

    def __init__(self, limit: int = 40) -> None:
        self.limit = limit
        self._hits: dict[int, dict[str, Any]] = {}
        self._by_chunk: dict[str, int] = {}

    def add(self, hit: dict[str, Any]) -> int | None:
        """登记一个知识块；已存在返回原编号，达到上限返回 None。"""
        chunk_id = hit["chunk_id"]
        if chunk_id in self._by_chunk:
            return self._by_chunk[chunk_id]
        if len(self._hits) >= self.limit:
            return None
        number = len(self._hits) + 1
        self._hits[number] = dict(hit)
        self._by_chunk[chunk_id] = number
        return number

    def get(self, n: int) -> dict[str, Any] | None:
        return self._hits.get(n)

    def text(self, n: int) -> str:
        hit = self._hits.get(n)
        return hit["text"] if hit else ""

    def __contains__(self, n: object) -> bool:
        return n in self._hits

    def __len__(self) -> int:
        return len(self._hits)

    def hits(self) -> list[dict[str, Any]]:
        """按编号顺序返回全部知识块。"""
        return [self._hits[n] for n in sorted(self._hits)]

    def numbers_for(self, chunk_ids: Iterable[str]) -> list[int]:
        return [self._by_chunk[c] for c in chunk_ids if c in self._by_chunk]

    def sources(self) -> dict[int, str]:
        """编号到原文的映射，供句子核验使用。"""
        return {n: hit["text"] for n, hit in self._hits.items()}

    def citations(self, used: Iterable[int]) -> list[dict[str, Any]]:
        """按编号升序生成与 API Citation 兼容的字典。"""
        result = []
        for n in sorted(set(used)):
            hit = self._hits.get(n)
            if not hit:
                continue
            result.append({
                "idx": n,
                "chunk_id": hit["chunk_id"],
                "doc_id": hit.get("doc_id", ""),
                "doc_title": hit.get("doc_title", ""),
                "section_path": hit.get("section_path", ""),
                "page": hit.get("page"),
                "snippet": hit["text"][:SNIPPET_CHARS],
                "source_url": hit.get("source_url"),
                "page_end": hit.get("page_end"),
                "article_number": hit.get("article_number"),
                "version_label": hit.get("version_label"),
                "effective_date": hit.get("effective_date"),
            })
        return result
