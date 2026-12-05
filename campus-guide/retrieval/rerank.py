# -*- coding: utf-8 -*-
"""重排模型适配器。

对“问题 + 候选段落”成对打分，把粗筛结果精排到 top_k。
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class Reranker(ABC):
    """重排模型统一接口。"""

    @abstractmethod
    def score(self, query: str, candidates: list[str]) -> list[float]:
        """给每个候选段落打相关性分数。

        Args:
            query: 用户问题。
            candidates: 候选段落文本列表。

        Returns:
            与 candidates 等长的分数列表，分数越高越相关。

        Raises:
            RuntimeError: 模型不可用或调用失败。
        """
        # TODO: 待实现
        raise NotImplementedError


class CloudReranker(Reranker):
    """云 API 重排实现。"""

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        """保存云服务配置。

        Args:
            api_key: 服务密钥。
            base_url: 接口地址。
            model: 模型名。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def score(self, query: str, candidates: list[str]) -> list[float]:
        """给每个候选段落打相关性分数。

        Args:
            query: 用户问题。
            candidates: 候选段落文本列表。

        Returns:
            与 candidates 等长的分数列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError


class LocalReranker(Reranker):
    """本地模型重排实现（bge-reranker-v2-m3）。"""

    def __init__(self, model_name: str, device: str | None = None) -> None:
        """保存本地模型配置。

        Args:
            model_name: 本地模型名或路径。
            device: 推理设备；None 表示由实现决定。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def score(self, query: str, candidates: list[str]) -> list[float]:
        """给每个候选段落打相关性分数。

        Args:
            query: 用户问题。
            candidates: 候选段落文本列表。

        Returns:
            与 candidates 等长的分数列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError
