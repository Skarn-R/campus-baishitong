# -*- coding: utf-8 -*-
"""大模型客户端适配器。"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from abc import ABC
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal, NotRequired, TypedDict

import httpx

import config
from agent.llm_guard import CallMetrics, RetryNotice, guarded_async_request, remaining

logger = logging.getLogger(__name__)

_UNSUPPORTED = re.compile(r"not support|unsupported|unknown (?:field|parameter)|unrecognized|extra inputs? are not permitted")
_TOOL_WORDS = re.compile(r"tool|function")


def _tools_rejected(detail: str) -> bool:
    """只在措辞明确表示不支持、且提到 tool/function 时才判定为不支持工具；其他 400/422 按普通错误处理。"""
    return bool(_UNSUPPORTED.search(detail) and _TOOL_WORDS.search(detail))


Role = Literal["system", "user", "assistant", "tool"]


class ChatMessage(TypedDict):
    """一条对话消息。"""

    role: Role
    content: str | None
    # role="tool" 时回填对应调用的 id。
    tool_call_id: NotRequired[str]
    # role="assistant" 时携带的工具调用，OpenAI 兼容格式。
    tool_calls: NotRequired[list[dict]]


@dataclass
class ToolCall:
    """模型发起的一次工具调用；arguments 为原始 JSON 字符串，由调用方解析校验。"""

    id: str
    name: str
    arguments: str


class ToolsUnsupported(RuntimeError):
    """上游明确拒绝 tools 参数，调用方应降级为预检索模式。"""


class LLMClient(ABC):
    """大模型统一接口；仅提供异步流式调用。"""

    @property
    def supports_tools(self) -> bool:
        """是否支持工具调用；测试替身可覆盖。"""
        return False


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


def _stream_event(line: str) -> tuple[str, list[dict], bool]:
    """解析一行 SSE：返回正文增量、工具调用分片与是否结束；忽略 reasoning_content。"""
    if not line.startswith("data:"):
        return "", [], False
    body = line[5:].strip()
    if body == "[DONE]":
        return "", [], True
    try:
        choice = json.loads(body)["choices"][0]
        delta = choice.get("delta") or {}
        text = delta.get("content")
        fragments = delta.get("tool_calls")
        return (
            text if isinstance(text, str) else "",
            [item for item in fragments if isinstance(item, dict)] if isinstance(fragments, list) else [],
            bool(choice.get("finish_reason")),
        )
    except (ValueError, TypeError, AttributeError, KeyError, IndexError):
        return "", [], False


def _merge_fragment(slots: dict[int, dict[str, str]], fragment: dict) -> None:
    index = fragment.get("index")
    slot = slots.setdefault(index if isinstance(index, int) else len(slots), {"id": "", "name": "", "arguments": ""})
    if isinstance(fragment.get("id"), str) and fragment["id"]:
        slot["id"] = fragment["id"]
    function = fragment.get("function") or {}
    if isinstance(function.get("name"), str):
        slot["name"] += function["name"]
    if isinstance(function.get("arguments"), str):
        slot["arguments"] += function["arguments"]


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

    @property
    def supports_tools(self) -> bool:
        return True

    def _params(self, messages: list[ChatMessage], temperature: float, stream: bool):
        return {
            "headers": {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            "json": {"model": self.model, "messages": messages, "temperature": temperature, "stream": stream},
        }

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

    async def chat_tools_async(
        self, pool: httpx.AsyncClient, messages: list[ChatMessage],
        tools: list[dict] | None, tool_choice: str | None, *, temperature: float, deadline: float,
        metrics: CallMetrics, on_retry: RetryNotice | None,
    ) -> AsyncGenerator[tuple[str, object], None]:
        """流式调用并产出 ("text", str) 与 ("tool_calls", list[ToolCall])。

        工具调用分片只在流结束时合并后一次性产出；首个分片起即视为已开始输出，不再重试。
        """
        payload: dict = {
            "model": self.model, "messages": messages, "temperature": temperature, "stream": True,
        }
        if tools:
            payload["tools"] = tools
            if tool_choice:
                payload["tool_choice"] = tool_choice
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        url = f"{self.base_url}/chat/completions"
        deadline = min(deadline, time.monotonic() + self.timeout)

        async def attempt(end: float) -> AsyncGenerator[tuple[str, object], None]:
            budget = remaining(end)
            timeout = httpx.Timeout(budget, connect=min(config.llm_connect_timeout(), budget))
            phase_end = min(end, time.monotonic() + config.llm_first_content_timeout())
            slots: dict[int, dict[str, str]] = {}
            started = False
            async with asyncio.timeout(remaining(phase_end)) as timer:
                async with pool.stream("POST", url, json=payload, headers=headers, timeout=timeout) as response:
                    if tools and response.status_code in (400, 422):
                        detail = (await response.aread()).decode("utf-8", "ignore").lower()
                        if _tools_rejected(detail):
                            logger.warning("llm tools rejected status=%s body=%s",
                                           response.status_code, detail[:200])
                            raise ToolsUnsupported("模型接口不支持工具调用")
                    response.raise_for_status()
                    lines = response.aiter_lines()
                    while True:
                        line = await anext(lines, None)
                        if line is None:
                            raise RuntimeError("模型响应在结束标记前中断")
                        text, fragments, finished = _stream_event(line)
                        events: list[tuple[str, object]] = []
                        if text and (started or text.strip()):
                            events.append(("text", text))
                        if fragments:
                            if not slots:
                                events.append(("tool_start", None))
                            for fragment in fragments:
                                _merge_fragment(slots, fragment)
                        if events:
                            started = True
                            phase_end = min(end, time.monotonic() + config.llm_stream_idle_timeout())
                            timer.reschedule(None)
                            for event in events:
                                yield event
                            timer.reschedule(asyncio.get_running_loop().time() + remaining(phase_end))
                        if finished:
                            calls = [
                                # 缺 id 时按序号补齐，保证 assistant.tool_calls 与 tool 消息配对一致
                                ToolCall(slot["id"] or f"call_{index}", slot["name"], slot["arguments"])
                                for index, slot in sorted(slots.items()) if slot["name"]
                            ]
                            if calls:
                                yield ("tool_calls", calls)
                            return

        try:
            async with aclosing(guarded_async_request(
                attempt, stream=True, deadline=deadline, metrics=metrics, on_retry=on_retry,
            )) as pieces:
                async for kind, value in pieces:
                    if kind != "tool_start":
                        yield kind, value
        except ToolsUnsupported:
            raise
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
