# -*- coding: utf-8 -*-
"""大模型客户端适配器。"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Literal, TypedDict

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

Role = Literal["system", "user", "assistant", "tool"]


class ChatMessage(TypedDict):
    """一条对话消息。"""

    role: Role
    content: str


class LLMClient(ABC):
    """大模型统一接口。"""

    @abstractmethod
    def chat(self, messages: list[ChatMessage], temperature: float) -> str:
        """发送对话并返回模型文本。"""
        raise NotImplementedError


class DeepSeekClient(LLMClient):
    """DeepSeek OpenAI 兼容接口实现。"""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float = 60.0,
    ) -> None:
        """保存 DeepSeek 配置。"""
        if not api_key:
            raise ValueError("api_key 不能为空")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def chat(self, messages: list[ChatMessage], temperature: float) -> str:
        """发送对话并返回模型文本。"""
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
            return data["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"DeepSeek 调用失败：{exc}") from exc


def load_llm_from_env() -> LLMClient | None:
    """按 .env 配置创建 DeepSeek 客户端；没有 Key 时返回 None。"""
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        return None
    return DeepSeekClient(
        api_key=api_key,
        base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        model=os.environ.get("LLM_MODEL", "deepseek-chat"),
    )
