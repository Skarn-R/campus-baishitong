# -*- coding: utf-8 -*-
"""大模型客户端适配器。"""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Iterator
from typing import Literal, TypedDict

import httpx

import config
from agent.llm_guard import guarded_request, remaining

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

    def chat_stream(self, messages: list[ChatMessage], temperature: float) -> Iterator[str]:
        """流式返回模型文本片段；默认退化为一次性返回。"""
        yield self.chat(messages, temperature)


class DeepSeekClient(LLMClient):
    """DeepSeek OpenAI 兼容接口实现。"""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float | None = None,
    ) -> None:
        """保存 DeepSeek 配置。"""
        if not api_key:
            raise ValueError("api_key 不能为空")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = config.llm_timeout() if timeout is None else min(600.0, max(0.01, timeout))

    def _request(
        self, messages: list[ChatMessage], temperature: float, stream: bool,
    ) -> Iterator[str]:
        payload = {"model": self.model, "messages": messages, "temperature": temperature, "stream": stream}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        url = f"{self.base_url}/chat/completions"

        def attempt(deadline: float) -> Iterator[str]:
            budget = remaining(deadline)
            timeout = httpx.Timeout(budget, connect=min(10.0, budget))
            with httpx.Client(timeout=timeout) as client:
                if not stream:
                    response = client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
                    yield response.json()["choices"][0]["message"]["content"]
                    return
                with client.stream("POST", url, headers=headers, json=payload) as response:
                    response.raise_for_status()
                    finished = False
                    for line in response.iter_lines():
                        remaining(deadline)
                        if not line.startswith("data:"):
                            continue
                        body = line[5:].strip()
                        if body == "[DONE]":
                            return
                        try:
                            choice = json.loads(body)["choices"][0]
                            delta = choice.get("delta", {}).get("content")
                        except (ValueError, KeyError, IndexError):
                            continue
                        if choice.get("finish_reason"):
                            finished = True
                        if delta:
                            yield delta
                    if not finished:
                        raise RuntimeError("模型响应在结束标记前中断")

        try:
            yield from guarded_request(attempt, stream=stream, timeout=self.timeout)
        except Exception as exc:
            raise RuntimeError(f"DeepSeek 调用失败：{type(exc).__name__}") from exc

    def chat_stream(self, messages: list[ChatMessage], temperature: float) -> Iterator[str]:
        """以 SSE 方式逐段产出文本。"""
        yield from self._request(messages, temperature, stream=True)

    def chat(self, messages: list[ChatMessage], temperature: float) -> str:
        """普通请求仅在收到完整正文后记录首字耗时。"""
        return "".join(self._request(messages, temperature, stream=False))


def load_llm_from_env() -> LLMClient | None:
    """按 .env 配置创建 DeepSeek 客户端；没有 Key 时返回 None。"""
    api_key = config.deepseek_api_key()
    if not api_key:
        return None
    return DeepSeekClient(
        api_key=api_key,
        base_url=config.deepseek_base_url(),
        model=config.llm_model(),
    )
