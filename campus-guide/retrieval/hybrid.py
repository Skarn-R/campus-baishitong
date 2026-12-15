# -*- coding: utf-8 -*-
"""检索层：向量召回 + BM25 召回 + RRF 融合 + 重排。"""
from __future__ import annotations

import logging
from typing import Any, NotRequired, TypedDict

from retrieval.embed import Embedder
from retrieval.rerank import Reranker
from retrieval.text import tokenize


class SearchHit(TypedDict):
    """检索返回的单条知识块。"""

    chunk_id: str
    doc_id: str
    text: str
    doc_title: str
    section_path: str
    page: int | None
    score: float
    source_url: str | None
    page_end: NotRequired[int | None]
    article_number: NotRequired[str | None]
    version_label: NotRequired[str | None]
    effective_date: NotRequired[str | None]


SEARCH_MODES = (None, "hybrid", "vector_only", "bm25_only", "no_rrf", "no_rerank")
"""检索模式；None 与 hybrid 等价。"""


def rrf_scores(
    vector_hits: list[tuple[str, float]],
    bm25_hits: list[tuple[str, float]],
    k: int,
) -> dict[str, float]:
    """计算倒数排名融合分数。"""
    if k <= 0:
        raise ValueError("k 必须为正整数")
    scores: dict[str, float] = {}
    for rank, (chunk_id, _) in enumerate(vector_hits, 1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    for rank, (chunk_id, _) in enumerate(bm25_hits, 1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


def rrf_fuse(
    vector_hits: list[tuple[str, float]],
    bm25_hits: list[tuple[str, float]],
    k: int,
    top_n: int,
) -> list[str]:
    """按倒数排名融合两路召回结果。"""
    if top_n <= 0:
        raise ValueError("top_n 必须为正整数")
    ranked = sorted(rrf_scores(vector_hits, bm25_hits, k).items(), key=lambda item: -item[1])
    return [chunk_id for chunk_id, _ in ranked[:top_n]]


class HybridRetriever:
    """双路召回与重排的检索器。"""

    def __init__(
        self,
        chunks: list[dict[str, Any]],
        embedder: Embedder,
        collection: Any,
        reranker: Reranker,
        recall_n: int = 20,
        rrf_k: int = 60,
        enriched: bool = False,
        semantic: bool = False,
    ) -> None:
        """保存检索依赖并构建 BM25 索引。

        Args:
            chunks: 知识库查询返回的知识块及其来源元数据。
            embedder: 嵌入模型适配器。
            collection: Chroma 集合；为空时只用 BM25。
            reranker: 重排模型适配器。
            recall_n: 每路召回条数。
            rrf_k: RRF 融合参数。
        """
        self.chunks = chunks
        self.embedder = embedder
        self.collection = collection
        self.reranker = reranker
        self.recall_n = recall_n
        self.rrf_k = rrf_k
        self.enriched = enriched
        self.semantic = semantic
        self.index_by_id = {chunk["chunk_id"]: index for index, chunk in enumerate(chunks)}
        self.corpus_tokens = [
            tokenize(self._search_text(chunk)) for chunk in chunks
        ]
        self.bm25 = None
        if self.corpus_tokens:
            try:
                from rank_bm25 import BM25Okapi

                self.bm25 = BM25Okapi(self.corpus_tokens)
            except ImportError:
                self.bm25 = None

    def _search_text(self, chunk: dict[str, Any]) -> str:
        if not self.enriched:
            return chunk.get("text", "")
        return "\n".join(str(chunk[key]) for key in ("doc_title", "section_path", "article_number", "text")
                         if chunk.get(key))

    def _metadata_recall(self, query: str, filters: dict[str, Any] | None) -> list[tuple[str, float]]:
        normalized = "".join(query.lower().split())
        matched = []
        for chunk in self.chunks:
            if not self._passes_filters(chunk, filters):
                continue
            keys = [str(chunk.get(key) or "").lower().replace(" ", "")
                    for key in ("doc_title", "article_number")]
            score = sum(len(key) for key in keys if len(key) >= 2 and key in normalized)
            if score:
                matched.append((chunk["chunk_id"], float(score)))
        return sorted(matched, key=lambda item: -item[1])[:10]

    def _passes_filters(self, chunk: dict[str, Any], filters: dict[str, Any] | None) -> bool:
        status = chunk.get("status")
        if status and status != "有效":
            return False
        if not filters:
            return True
        dept = filters.get("dept")
        if dept and chunk.get("dept") and dept not in str(chunk["dept"]):
            return False
        audience = filters.get("audience")
        if audience:
            audiences = chunk.get("audience") or []
            if isinstance(audiences, str):
                audiences = [audiences]
            if audience not in audiences:
                return False
        return True

    def _bm25_recall(self, query: str, filters: dict[str, Any] | None) -> list[tuple[str, float]]:
        if self.bm25 is None or not self.chunks:
            return []
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        scores = self.bm25.get_scores(query_tokens)
        order = sorted(range(len(self.chunks)), key=lambda index: -float(scores[index]))
        hits: list[tuple[str, float]] = []
        for index in order:
            score = float(scores[index])
            if score <= 0:
                continue
            chunk = self.chunks[index]
            if not self._passes_filters(chunk, filters):
                continue
            hits.append((chunk["chunk_id"], score))
            if len(hits) >= self.recall_n:
                break
        return hits

    def _vector_recall(self, query: str, filters: dict[str, Any] | None) -> list[tuple[str, float]]:
        if self.collection is None or not self.chunks:
            return []
        try:
            metadata: dict[str, Any] = {}
            if self.enriched:
                processing = sorted({chunk["processing_id"] for chunk in self.chunks
                                     if self._passes_filters(chunk, filters) and chunk.get("processing_id")})
                if not processing:
                    return []
                metadata["where"] = {"processing": {"$in": processing}}
            result = self.collection.query(
                query_embeddings=[self.embedder.embed_query(query)],
                n_results=self.recall_n,
                include=["distances"],
                **metadata,
            )
        except Exception:
            logging.getLogger("campus_guide").warning("向量召回失败，本次查询使用可用的关键词结果", exc_info=True)
            return []
        ids = (result.get("ids") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[tuple[str, float]] = []
        for chunk_id, distance in zip(ids, distances):
            index = self.index_by_id.get(chunk_id)
            if index is None:
                continue
            chunk = self.chunks[index]
            if not self._passes_filters(chunk, filters):
                continue
            hits.append((chunk_id, 1.0 / (1.0 + float(distance))))
        return hits

    def _candidates_by_mode(
        self,
        vector_hits: list[tuple[str, float]],
        bm25_hits: list[tuple[str, float]],
        mode: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        """按检索模式确定候选块顺序。"""
        ids: list[str]
        if mode == "bm25_only":
            ids = [chunk_id for chunk_id, _ in bm25_hits][:limit]
        elif mode == "vector_only":
            ids = [chunk_id for chunk_id, _ in vector_hits][:limit]
        elif mode == "no_rrf":
            # 关闭 RRF：先按向量顺序，再补 BM25 独有的命中
            ids = [chunk_id for chunk_id, _ in vector_hits]
            seen = set(ids)
            for chunk_id, _ in bm25_hits:
                if chunk_id not in seen:
                    ids.append(chunk_id)
                    seen.add(chunk_id)
            ids = ids[:limit]
        else:
            ids = rrf_fuse(vector_hits, bm25_hits, k=self.rrf_k, top_n=limit)
        return [self.chunks[self.index_by_id[chunk_id]] for chunk_id in ids if chunk_id in self.index_by_id]

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict[str, Any] | None = None,
        mode: str | None = None,
    ) -> list[SearchHit]:
        """执行召回与排序。

        Args:
            query: 用户问题。
            top_k: 返回条数。
            filters: 部门、人群过滤。
            mode: 检索模式，取值见 SEARCH_MODES。None 与 hybrid 等价；
                vector_only/bm25_only 只走单路召回，no_rrf 不做融合，
                no_rerank 保留融合顺序、不按重排结果重排。

        Returns:
            命中知识块；`score` 始终为重排相关性分数，用于拒答阈值与展示，
            但只有默认模式下该分数参与排序。
        """
        if mode not in SEARCH_MODES:
            raise ValueError(f"不支持的检索模式：{mode}")
        if not self.chunks or top_k <= 0:
            return []
        vector_hits = [] if mode == "bm25_only" else self._vector_recall(query, filters)
        bm25_hits = [] if mode == "vector_only" else self._bm25_recall(query, filters)
        metadata = self._metadata_recall(query, filters) if self.enriched and mode in (None, "hybrid") else []
        candidates = self._candidates_by_mode(
            vector_hits, bm25_hits, mode, limit=max(top_k * 4, self.recall_n)
        )
        if metadata:
            fused = rrf_scores(vector_hits, bm25_hits, self.rrf_k)
            for position, (chunk_id, _) in enumerate(metadata, 1):
                fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (self.rrf_k + position)
            candidates = [self.chunks[self.index_by_id[key]] for key in
                          sorted(fused, key=fused.__getitem__, reverse=True)[:max(top_k * 4, self.recall_n)]]
        if not candidates:
            return []
        relevance = self.reranker.score(query, [self._search_text(candidate) for candidate in candidates])
        if mode in (None, "hybrid"):
            if self.semantic:
                similarities = dict(vector_hits)
                relevance = [
                    max(score, max(0.0, similarities.get(row["chunk_id"], 0.0) - .40) * .8)
                    for row, score in zip(candidates, relevance, strict=True)
                ]
            scored = sorted(zip(candidates, relevance), key=lambda item: -item[1])
        else:
            scored = list(zip(candidates, relevance))
        hits: list[SearchHit] = []
        seen = set()
        for chunk, score in scored:
            identity = (chunk.get("doc_id"), chunk.get("section_path"), chunk.get("text"))
            if self.enriched and identity in seen:
                continue
            seen.add(identity)
            hits.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "doc_id": chunk.get("doc_id", ""),
                    "text": chunk.get("text", ""),
                    "doc_title": chunk.get("doc_title", ""),
                    "section_path": chunk.get("section_path", ""),
                    "page": chunk.get("page"),
                    "score": round(float(score), 6),
                    "source_url": chunk.get("source_url"),
                }
            )
            if self.enriched:
                hits[-1]["page_end"] = chunk.get("page_end")
                hits[-1]["article_number"] = chunk.get("article_number")
                hits[-1]["version_label"] = chunk.get("version_label")
                hits[-1]["effective_date"] = chunk.get("effective_date")
            if len(hits) == top_k:
                break
        return hits
