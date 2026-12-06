# -*- coding: utf-8 -*-
"""检索层：向量召回 + BM25 召回 + RRF 融合 + 重排。"""
from __future__ import annotations

from typing import Any, TypedDict

from retrieval.embed import Embedder
from retrieval.rerank import Reranker
from retrieval.text import tokenize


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
    """按倒数排名融合两路召回结果。"""
    if k <= 0 or top_n <= 0:
        raise ValueError("k 与 top_n 必须为正整数")
    scores: dict[str, float] = {}
    for rank, (chunk_id, _) in enumerate(vector_hits, 1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    for rank, (chunk_id, _) in enumerate(bm25_hits, 1):
        scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    ranked = sorted(scores.items(), key=lambda item: -item[1])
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
    ) -> None:
        """保存检索依赖并构建 BM25 索引。

        Args:
            chunks: 知识块列表，字段见 ChunkMetadata。
            embedder: 嵌入模型适配器。
            collection: Chroma 集合；为空时只用 BM25。
            reranker: 重排模型适配器。
            recall_n: 每路召回条数。
        """
        self.chunks = chunks
        self.embedder = embedder
        self.collection = collection
        self.reranker = reranker
        self.recall_n = recall_n
        self.index_by_id = {chunk["chunk_id"]: index for index, chunk in enumerate(chunks)}
        self.corpus_tokens = [tokenize(chunk.get("text", "")) for chunk in chunks]
        self.bm25 = None
        if self.corpus_tokens:
            try:
                from rank_bm25 import BM25Okapi

                self.bm25 = BM25Okapi(self.corpus_tokens)
            except ImportError:
                self.bm25 = None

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
            result = self.collection.query(
                query_embeddings=[self.embedder.embed_query(query)],
                n_results=self.recall_n,
                include=["distances"],
            )
        except Exception:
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

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict[str, Any] | None = None,
    ) -> list[SearchHit]:
        """执行双路召回、RRF 融合与重排。"""
        if not self.chunks or top_k <= 0:
            return []
        vector_hits = self._vector_recall(query, filters)
        bm25_hits = self._bm25_recall(query, filters)
        fused = rrf_fuse(vector_hits, bm25_hits, k=60, top_n=max(top_k * 4, self.recall_n))
        candidates = [self.chunks[self.index_by_id[chunk_id]] for chunk_id in fused]
        if not candidates:
            return []
        rerank_scores = self.reranker.score(query, [candidate.get("text", "") for candidate in candidates])
        ranked = sorted(
            zip(candidates, rerank_scores),
            key=lambda item: -item[1],
        )[:top_k]
        hits: list[SearchHit] = []
        for chunk, score in ranked:
            hits.append(
                {
                    "chunk_id": chunk["chunk_id"],
                    "text": chunk.get("text", ""),
                    "doc_title": chunk.get("doc_title", ""),
                    "section_path": chunk.get("section_path", ""),
                    "page": chunk.get("page"),
                    "score": round(float(score), 6),
                    "source_url": chunk.get("source_url"),
                }
            )
        return hits
