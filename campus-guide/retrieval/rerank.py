# -*- coding: utf-8 -*-
"""重排模型适配器。

当前默认使用本地词面重排：查询与候选段落的 token 重合度 + 短语命中。
它不是 cross-encoder，但能作为可运行的重排基线；后续可替换为 bge-reranker。
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from retrieval.text import normalize, tokenize


class Reranker(ABC):
    """重排模型统一接口。"""

    @abstractmethod
    def score(self, query: str, candidates: list[str]) -> list[float]:
        """给每个候选段落打相关性分数。"""
        raise NotImplementedError


class LocalOverlapReranker(Reranker):
    """基于词面重合的本地重排。"""

    def score(self, query: str, candidates: list[str]) -> list[float]:
        """按 token 覆盖率与整句命中打分。

        Args:
            query: 用户问题。
            candidates: 候选段落文本列表。

        Returns:
            与 candidates 等长的分数列表，范围 0—1。
        """
        query_tokens = set(tokenize(query))
        if not query_tokens:
            return [0.0 for _ in candidates]
        query_text = normalize(query)
        scores: list[float] = []
        for candidate in candidates:
            candidate_tokens = set(tokenize(candidate))
            overlap = len(query_tokens & candidate_tokens) / len(query_tokens)
            phrase = 1.0 if query_text and query_text in normalize(candidate) else 0.0
            scores.append(round(0.7 * overlap + 0.3 * phrase, 6))
        return scores


class CloudReranker(Reranker):
    """云 API 重排实现（预留，当前未启用）。"""

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        """保存云服务配置。"""
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

    def score(self, query: str, candidates: list[str]) -> list[float]:
        """云重排尚未实现。"""
        raise NotImplementedError("云重排尚未实现")


class LocalReranker(Reranker):
    """本地 bge-reranker 实现（预留，当前未启用）。"""

    def __init__(self, model_name: str, device: str | None = None) -> None:
        """保存本地模型配置。"""
        self.model_name = model_name
        self.device = device

    def score(self, query: str, candidates: list[str]) -> list[float]:
        """本地 bge 重排尚未实现。"""
        raise NotImplementedError("本地 bge 重排尚未实现")
