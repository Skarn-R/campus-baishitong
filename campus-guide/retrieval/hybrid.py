# -*- coding: utf-8 -*-
"""检索层：向量召回 + BM25 召回 + RRF 融合。

两路各取 recall_n 条，按排名融合去重，再交给重排模型。
"""
from __future__ import annotations

from typing import Any, TypedDict

from retrieval.embed import Embedder
from retrieval.rerank import Reranker


class SearchHit(TypedDict):
    """检索返回的单条知识块。"""

    chunk_id: str
    text: str
    doc_title: str
    section_path: str
    page: int | None
    score: float
    source_url: str | None


def rrf_fuse(
    vector_hits: list[tuple[str, float]],
    bm25_hits: list[tuple[str, float]],
    k: int,
    top_n: int,
) -> list[str]:
    """按倒数排名融合两路召回结果。

    Args:
        vector_hits: 向量召回结果，已按分数降序。
        bm25_hits: BM25 召回结果，已按分数降序。
        k: RRF 平滑参数。
        top_n: 融合后保留条数。

    Returns:
        去重后的 chunk_id 列表，按融合分数降序。

    Raises:
        ValueError: k 或 top_n 非法。
    """
    # TODO: 待实现
    raise NotImplementedError


class HybridRetriever:
    """双路召回与重排的检索器。"""

    def __init__(
        self,
        embedder: Embedder,
        vector_store: Any,
        bm25_index: Any,
        reranker: Reranker,
    ) -> None:
        """保存检索依赖。

        Args:
            embedder: 嵌入模型适配器。
            vector_store: 向量库客户端（Chroma）。
            bm25_index: BM25 索引。
            reranker: 重排模型适配器。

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
        """执行双路召回、融合与重排。

        Args:
            query: 用户问题。
            top_k: 最终返回条数。
            filters: 身份、部门、适用人群等过滤条件。

        Returns:
            按相关性降序的知识块列表。

        Raises:
            ValueError: query 为空或 top_k 非法。
            RuntimeError: 向量库或重排模型不可用。
        """
        # TODO: 待实现
        raise NotImplementedError
