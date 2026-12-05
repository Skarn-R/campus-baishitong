# -*- coding: utf-8 -*-
"""嵌入模型适配器。

建库时对每个块算向量，提问时对问题算向量；具体供应商由配置决定。
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class Embedder(ABC):
    """嵌入模型统一接口。"""

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """把一组文本编码为向量。

        Args:
            texts: 待编码文本列表。

        Returns:
            与输入等长的向量列表。

        Raises:
            RuntimeError: 模型不可用或调用失败。
        """
        # TODO: 待实现
        raise NotImplementedError

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """把单条查询编码为向量。

        Args:
            text: 查询文本。

        Returns:
            查询向量。

        Raises:
            RuntimeError: 模型不可用或调用失败。
        """
        # TODO: 待实现
        raise NotImplementedError


class CloudEmbedder(Embedder):
    """云 API 嵌入实现。"""

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        """保存云服务配置。

        Args:
            api_key: 服务密钥。
            base_url: 接口地址。
            model: 模型名。

        Returns:
            无。

        Raises:
            ValueError: 必填配置为空。
        """
        # TODO: 待实现
        raise NotImplementedError

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """把一组文本编码为向量。

        Args:
            texts: 待编码文本列表。

        Returns:
            与输入等长的向量列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def embed_query(self, text: str) -> list[float]:
        """把单条查询编码为向量。

        Args:
            text: 查询文本。

        Returns:
            查询向量。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError


class LocalEmbedder(Embedder):
    """本地模型嵌入实现（bge-m3）。"""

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

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """把一组文本编码为向量。

        Args:
            texts: 待编码文本列表。

        Returns:
            与输入等长的向量列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def embed_query(self, text: str) -> list[float]:
        """把单条查询编码为向量。

        Args:
            text: 查询文本。

        Returns:
            查询向量。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError
