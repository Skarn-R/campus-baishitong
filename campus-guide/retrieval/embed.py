# -*- coding: utf-8 -*-
"""嵌入模型适配器。

当前默认使用本地字符哈希向量：无需 API Key、无需下载模型，
把中文 bigram 通过 CRC32 哈希到固定维度并做 L2 归一化。
它不是语义模型，但能作为向量召回的可运行基线；后续可替换为云 API 或 bge。
"""
from __future__ import annotations

import math
import zlib
from abc import ABC, abstractmethod
from collections import Counter

from retrieval.text import tokenize


class Embedder(ABC):
    """嵌入模型统一接口。"""

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """把一组文本编码为向量。"""
        raise NotImplementedError

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """把单条查询编码为向量。"""
        raise NotImplementedError


class LocalHashEmbedder(Embedder):
    """本地字符 bigram 哈希向量。"""

    def __init__(self, dim: int = 512) -> None:
        """保存向量维度。

        Args:
            dim: 向量维度，必须为正整数。

        Raises:
            ValueError: dim 非正。
        """
        if dim <= 0:
            raise ValueError("dim 必须为正整数")
        self.dim = dim

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        tokens = tokenize(text)
        if not tokens:
            return vector
        for token, count in Counter(tokens).items():
            hashed = zlib.crc32(token.encode("utf-8"))
            sign = 1.0 if (hashed >> 31) & 1 else -1.0
            index = hashed % self.dim
            vector[index] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """把一组文本编码为向量。"""
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        """把单条查询编码为向量。"""
        return self._embed(text)


class CloudEmbedder(Embedder):
    """云 API 嵌入实现（预留，当前未启用）。"""

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        """保存云服务配置。"""
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """云嵌入尚未实现。"""
        raise NotImplementedError("云嵌入尚未实现")

    def embed_query(self, text: str) -> list[float]:
        """云嵌入尚未实现。"""
        raise NotImplementedError("云嵌入尚未实现")


class LocalEmbedder(Embedder):
    """本地 bge-m3 嵌入实现（预留，当前未启用）。"""

    def __init__(self, model_name: str, device: str | None = None) -> None:
        """保存本地模型配置。"""
        self.model_name = model_name
        self.device = device

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """本地 bge 尚未实现。"""
        raise NotImplementedError("本地 bge 嵌入尚未实现")

    def embed_query(self, text: str) -> list[float]:
        """本地 bge 尚未实现。"""
        raise NotImplementedError("本地 bge 嵌入尚未实现")
