# -*- coding: utf-8 -*-
"""检索层门面。

编排层只依赖本模块，不直接接触向量库、BM25 或重排实现。
"""
from __future__ import annotations

from typing import Any

from retrieval.cite import CitationProblem
from retrieval.hybrid import HybridRetriever, SearchHit


class RetrievalService:
    """对外提供检索与引用校验能力。"""

    def __init__(self, retriever: HybridRetriever) -> None:
        """保存检索器。

        Args:
            retriever: 双路召回与重排实现。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        """检索与问题相关的知识块。

        Args:
            query: 用户问题。
            top_k: 返回条数。
            filters: 身份、部门、适用人群等过滤条件。

        Returns:
            按相关性降序的知识块列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def verify(
        self,
        answer: str,
        citations: dict[int, str],
    ) -> list[CitationProblem]:
        """校验答案引用。

        Args:
            answer: 含 [n] 标注的答案文本。
            citations: 引用编号到原文片段的映射。

        Returns:
            支撑不足的句子列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError
