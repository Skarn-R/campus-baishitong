# -*- coding: utf-8 -*-
"""大模型客户端适配器。

只负责协议与配置；具体供应商调用在实现阶段补全。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal, TypedDict

Role = Literal["system", "user", "assistant", "tool"]


class ChatMessage(TypedDict):
    """一条对话消息。"""

    role: Role
    content: str


class LLMClient(ABC):
    """大模型统一接口。"""

    @abstractmethod
    def chat(self, messages: list[ChatMessage], temperature: float) -> str:
        """发送对话并返回模型文本。

        Args:
            messages: 完整对话消息列表。
            temperature: 采样温度。

        Returns:
            模型返回的文本内容。

        Raises:
            RuntimeError: 网络错误、限流或鉴权失败。
        """
        # TODO: 待实现
        raise NotImplementedError


class DeepSeekClient(LLMClient):
    """DeepSeek OpenAI 兼容接口实现。"""

    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        """保存 DeepSeek 配置。

        Args:
            api_key: API Key。
            base_url: 接口基地址。
            model: 模型名。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def chat(self, messages: list[ChatMessage], temperature: float) -> str:
        """发送对话并返回模型文本。

        Args:
            messages: 完整对话消息列表。
            temperature: 采样温度。

        Returns:
            模型返回的文本内容。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError
