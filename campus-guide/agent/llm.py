# -*- coding: utf-8 -*-
"""大模型客户端适配器。"""
from __future__ import annotations

import asyncio
import json
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing
from typing import Literal, TypedDict

import httpx

import config
from agent.llm_guard import CallMetrics, RetryNotice, guarded_async_request, guarded_request, remaining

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


def _connection_limits() -> httpx.Limits:
    return httpx.Limits(
        max_connections=config.llm_max_connections(),
        max_keepalive_connections=config.llm_max_keepalive_connections(),
        keepalive_expiry=config.llm_keepalive_expiry(),
    )


def open_async_pool() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        limits=_connection_limits(),
        trust_env=config.use_system_proxy(config.deepseek_base_url()),
    )


def _stream_line(line: str) -> tuple[str, bool]:
    """只返回兼容协议的正文，推理和统计分片不视为正文。"""
    if not line.startswith("data:"):
        return "", False
    body = line[5:].strip()
    if body == "[DONE]":
        return "", True
    try:
        choice = json.loads(body)["choices"][0]
        delta = (choice.get("delta") or {}).get("content")
        return delta if isinstance(delta, str) else "", bool(choice.get("finish_reason"))
    except (ValueError, TypeError, AttributeError, KeyError, IndexError):
        return "", False


class DeepSeekClient(LLMClient):
    """DeepSeek OpenAI 兼容接口实现。"""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout: float | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        """保存 DeepSeek 配置。"""
        if not api_key:
            raise ValueError("api_key 不能为空")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = config.llm_timeout() if timeout is None else min(600.0, max(0.01, timeout))
        self._client = client or httpx.Client(
            limits=_connection_limits(),
            trust_env=config.use_system_proxy(self.base_url),
        )

    def with_timeout(self, seconds: float) -> DeepSeekClient:
        """单次调用使用剩余预算，避免调整共享客户端影响并发请求。"""
        return DeepSeekClient(
            self.api_key, self.base_url, self.model, min(self.timeout, seconds),
            client=self._client,
        )

    def close(self) -> None:
        """释放进程级 HTTP 连接池。"""
        self._client.close()

    def _params(self, messages: list[ChatMessage], temperature: float, stream: bool):
        return {
            "headers": {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            "json": {"model": self.model, "messages": messages, "temperature": temperature, "stream": stream},
        }

    def _request(
        self, messages: list[ChatMessage], temperature: float, stream: bool,
    ) -> Iterator[str]:
        params = self._params(messages, temperature, stream)
        url = f"{self.base_url}/chat/completions"

        def attempt(deadline: float) -> Iterator[str]:
            budget = remaining(deadline)
            timeout = httpx.Timeout(budget, connect=min(10.0, budget))
            if not stream:
                response = self._client.post(url, **params, timeout=timeout)
                response.raise_for_status()
                yield response.json()["choices"][0]["message"]["content"]
                return
            with self._client.stream("POST", url, **params, timeout=timeout) as response:
                response.raise_for_status()
                finished = False
                for line in response.iter_lines():
                    remaining(deadline)
                    delta, finished = _stream_line(line)
                    if delta:
                        yield delta
                    if finished:
                        return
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

    async def request_async(
        self, pool: httpx.AsyncClient, messages: list[ChatMessage], temperature: float, *,
        stream: bool, deadline: float, metrics: CallMetrics, on_retry: RetryNotice | None,
    ) -> AsyncGenerator[str, None]:
        params = self._params(messages, temperature, stream)
        url = f"{self.base_url}/chat/completions"
        deadline = min(deadline, time.monotonic() + self.timeout)

        async def attempt(end: float) -> AsyncGenerator[str, None]:
            budget = remaining(end)
            timeout = httpx.Timeout(budget, connect=min(config.llm_connect_timeout(), budget))
            if not stream:
                async with asyncio.timeout(budget):
                    response = await pool.post(url, **params, timeout=timeout)
                    response.raise_for_status()
                    content = response.json()["choices"][0]["message"]["content"]
                if isinstance(content, str) and content.strip():
                    yield content
                return
            phase_end = min(end, time.monotonic() + config.llm_first_content_timeout())
            # 分阶段截止时间只在读取时生效，推理和空行不会延长等待。
            async with asyncio.timeout(remaining(phase_end)) as timer:
                async with pool.stream("POST", url, **params, timeout=timeout) as response:
                    response.raise_for_status()
                    lines = response.aiter_lines()
                    while True:
                        line = await anext(lines, None)
                        if line is None:
                            raise RuntimeError("模型响应在结束标记前中断")
                        delta, finished = _stream_line(line)
                        if delta:
                            if delta.strip():
                                phase_end = min(end, time.monotonic() + config.llm_stream_idle_timeout())
                            # 下游消费缓慢时仍由总预算约束，空闲计时只针对模型读取。
                            timer.reschedule(None)
                            yield delta
                            timer.reschedule(asyncio.get_running_loop().time() + remaining(phase_end))
                        if finished:
                            return

        try:
            async with aclosing(guarded_async_request(
                attempt, stream=stream, deadline=deadline, metrics=metrics, on_retry=on_retry,
            )) as pieces:
                async for piece in pieces:
                    yield piece
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"DeepSeek 调用失败：{type(exc).__name__}") from exc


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
