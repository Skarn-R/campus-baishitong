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
from threading import Lock
from typing import Any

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
    """本地 bge 嵌入实现（sentence-transformers）。

    默认模型 ``BAAI/bge-small-zh-v1.5``（约 100 MB），
    切换模型或首次使用需联网下载，之后完全离线可用。
    更换嵌入模型后必须重建向量索引（kb.build_all --mode full）。
    """

    def __init__(self, model_name: str = "BAAI/bge-small-zh-v1.5") -> None:
        """懒加载 sentence-transformers 模型。"""
        self.model_name = model_name
        self._model = None
        self._lock = Lock()

    def _load(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer  # type: ignore[import]
            except ImportError as exc:
                raise RuntimeError(
                    "bge 嵌入需要 sentence-transformers，请先执行：pip install sentence-transformers>=3.0"
                ) from exc
            self._model = SentenceTransformer(self.model_name, device="cpu", local_files_only=True)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """批量编码文本为归一化向量。"""
        with self._lock:
            model = self._load()
            tokenizer = model.tokenizer
            budget = model.max_seq_length - tokenizer.num_special_tokens_to_add(pair=False)
            if budget <= 0:
                raise RuntimeError("BGE 模型的输入长度无效")
            tokenized = tokenizer(texts, add_special_tokens=False, truncation=False)["input_ids"]
            passages, owners = [], []
            for index, (text, ids) in enumerate(zip(texts, tokenized, strict=True)):
                if len(ids) <= budget:
                    passages.append(text)
                    owners.append(index)
                    continue
                for start in range(0, len(ids), max(1, budget - 32)):
                    passages.append(tokenizer.decode(ids[start:start + budget], skip_special_tokens=True))
                    owners.append(index)
                    if start + budget >= len(ids):
                        break
            vectors = model.encode(passages, normalize_embeddings=True)
            result = [[0.0] * len(vectors[0]) for _ in texts] if texts else []
            for index, vector in zip(owners, vectors, strict=True):
                for j, value in enumerate(vector):
                    result[index][j] += float(value)
            return [[value / (math.hypot(*vector) or 1) for value in vector] for vector in result]

    def embed_query(self, text: str) -> list[float]:
        """编码单条查询（加查询前缀，提升 bge 检索效果）。"""
        prefixed = f"为这个句子生成表示以用于检索相关文章：{text}"
        return self.embed_texts([prefixed])[0]


def create_embedder(provider: str | None = None, model: str | None = None) -> Embedder:
    """根据 EMBEDDING_PROVIDER 返回对应的嵌入实现。

    provider:
        ``hash``（默认）：本地字符 bigram 哈希，无需依赖，可运行基线。
        ``bge``：本地 sentence-transformers，需 pip install sentence-transformers。
    """
    p = (provider or "hash").lower().strip()
    if p == "bge":
        m = model or "BAAI/bge-small-zh-v1.5"
        return LocalEmbedder(m)
    return LocalHashEmbedder()
