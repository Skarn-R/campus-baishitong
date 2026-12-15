"""查询阶段展开相关章节。缓存只属于一个检索快照。"""
from collections import defaultdict
from functools import lru_cache
from typing import Any

from retrieval.document_view import Passage, read_document
from retrieval.text import tokenize


class Reader:
    def __init__(self, chunks: list[dict[str, Any]]) -> None:
        docs = defaultdict(list)
        for chunk in chunks:
            docs[chunk["doc_id"]].append(chunk)
        # public_chunks 已按文档和块序号排序。换快照时连同缓存一起释放。
        self._view = lru_cache(maxsize=64)(lambda key: read_document(docs.get(key, [])))

    def expand(self, doc_id: str, anchors: set[str], queries: list[str], mode: str) -> list[Passage]:
        view = self._view(doc_id)
        positions = [i for i, p in enumerate(view) if p.hit["chunk_id"] in anchors]
        if not positions:
            return []
        terms = set(tokenize(" ".join(queries)))
        if mode == "document" and len(view) <= 30:
            return list(view)
        if mode == "neighbors":
            return [p for i, p in enumerate(view) if any(abs(i - j) <= 1 for j in positions)][:60]
        chapters = {view[i].chapter for i in positions}
        groups = [[p for p in view if p.chapter == chapter] for chapter in sorted(chapters)]

        def strength(group: list[Passage]) -> int:
            return sum(len(terms.intersection(tokenize(p.hit["text"]))) for p in group
                       if p.hit["chunk_id"] in anchors or p.total)

        if mode == "siblings":
            groups = [g for g in groups if sum(bool(p.item) for p in g) >= 2]
            return max(groups, key=strength, default=[])[:60]
        if mode == "section":
            paths = {view[i].hit["section_path"] for i in positions}
            return [p for p in view if p.chapter in chapters and p.hit["section_path"] in paths][:60]
        return []
