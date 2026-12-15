# -*- coding: utf-8 -*-
"""检索层门面。"""
from __future__ import annotations

from typing import Any

from retrieval.cite import CitationProblem, verify_citations
from retrieval.expansion import Reader
from retrieval.hybrid import HybridRetriever, SearchHit


class RetrievalService:
    """对外提供检索与引用校验能力。"""

    def __init__(self, retriever: HybridRetriever) -> None:
        """保存检索器。"""
        self.retriever = retriever
        self.reader = Reader(retriever.chunks)

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict[str, Any] | None = None,
        mode: str | None = None,
    ) -> list[SearchHit]:
        """检索与问题相关的知识块；mode 见 retrieval.hybrid.SEARCH_MODES。"""
        return self.retriever.search(query, top_k=top_k, filters=filters, mode=mode)

    def verify(
        self,
        answer: str,
        citations: dict[int, str],
    ) -> list[CitationProblem]:
        """校验答案引用。"""
        return verify_citations(answer, citations)
