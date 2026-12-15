"""模型请求调度：所有客户端共用进程内并发额度，按一次逻辑调用记录指标。"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterator
from contextlib import aclosing
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

import httpx

import config

_logger = logging.getLogger("campus_guide")
_slots = threading.Condition()
_active = 0
_waiters: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()


def _acquire(timeout: float) -> bool:
    global _active
    with _slots:
        if not _slots.wait_for(lambda: _active < config.llm_max_concurrency(), timeout):
            return False
        _active += 1
        return True


def _release() -> None:
    global _active
    with _slots:
        _active -= 1
        _slots.notify()
        for loop, ready in _waiters:
            loop.call_soon_threadsafe(ready.set)


async def _acquire_async(timeout: float) -> bool:
    global _active
    ready = asyncio.Event()
    waiter = (asyncio.get_running_loop(), ready)
    deadline = time.monotonic() + timeout
    try:
        while True:
            with _slots:
                if _active < config.llm_max_concurrency():
                    _active += 1
                    return True
                ready.clear()
                _waiters.add(waiter)
            if time.monotonic() >= deadline:
                return False
            try:
                await asyncio.wait_for(ready.wait(), deadline - time.monotonic())
            except TimeoutError:
                return False
    finally:
        with _slots:
            _waiters.discard(waiter)


def _retry_after(value: str) -> float:
    """兼容 Retry-After 秒数及 HTTP 日期。"""
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError, OSError):
            return 0.0


def remaining(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("模型调用超时")
    return seconds


@dataclass
class CallMetrics:
    """记录物理请求次数，跨规划和生成共享同一轮统计。"""

    attempts: int = 0
    retries: int = 0


RetryNotice = Callable[[int, float], Awaitable[None]]


async def guarded_async_request(
    request: Callable[[float], AsyncGenerator[str, None]], *, stream: bool, deadline: float,
    metrics: CallMetrics, on_retry: RetryNotice | None = None,
) -> AsyncGenerator[str, None]:
    start = time.monotonic()
    wait = backoff = 0.0
    first: float | None = None
    attempts = limited = 0
    outcome = "cancelled"
    try:
        while True:
            queued = time.monotonic()
            acquired = await _acquire_async(min(config.llm_queue_timeout(), remaining(deadline)))
            wait += time.monotonic() - queued
            if not acquired:
                outcome = "queue_timeout"
                raise TimeoutError("模型并发已满，排队超时")
            try:
                remaining(deadline)
                attempts += 1
                metrics.attempts += 1
                metrics.retries += int(attempts > 1)
                async with aclosing(request(deadline)) as pieces:
                    async for piece in pieces:
                        if not piece.strip():
                            if first is not None:
                                yield piece
                            continue
                        if first is None:
                            first = time.monotonic() - start
                        yield piece
                outcome = "ok" if first is not None else "empty"
                return
            except (httpx.HTTPStatusError, httpx.ConnectError, httpx.ConnectTimeout) as exc:
                retry_after = 0.0
                if isinstance(exc, httpx.HTTPStatusError):
                    status = exc.response.status_code
                    if status not in (429, 502, 503):
                        raise
                    limited += int(status == 429)
                    retry_after = _retry_after(exc.response.headers.get("Retry-After", ""))
                if first is not None or metrics.retries >= config.llm_max_retries():
                    raise
                delay = max(config.llm_retry_backoff() * 2 ** (attempts - 1), retry_after)
                if delay >= remaining(deadline):
                    raise
            finally:
                _release()
            if on_retry:
                await on_retry(attempts + 1, delay)
            before = time.monotonic()
            await asyncio.sleep(delay)
            backoff += time.monotonic() - before
    except (TimeoutError, httpx.TimeoutException):
        if outcome != "queue_timeout":
            outcome = "timeout"
        raise
    except httpx.HTTPStatusError as exc:
        outcome = f"http_{exc.response.status_code}"
        raise
    except Exception as exc:
        outcome = type(exc).__name__
        raise
    finally:
        _logger.info(json.dumps({
            "event": "llm_timing", "stream": stream, "outcome": outcome,
            "wait_ms": round(wait * 1000), "backoff_ms": round(backoff * 1000),
            "first_token_ms": None if first is None else round(first * 1000),
            "total_ms": round((time.monotonic() - start) * 1000),
            "attempts": attempts, "retries": max(0, attempts - 1), "rate_limited": limited,
        }))


def guarded_request(
    request: Callable[[float], Iterator[str]], *, stream: bool, timeout: float,
) -> Iterator[str]:
    """请求函数接收同一个单调时钟截止时间，退避时不占用并发名额。"""
    start = time.monotonic()
    deadline = start + timeout
    wait = backoff = 0.0
    first = None
    attempts = limited = 0
    outcome = "cancelled"
    retries = config.llm_max_retries()
    try:
        while True:
            queue_budget = min(config.llm_queue_timeout(), remaining(deadline))
            queued = time.monotonic()
            acquired = _acquire(queue_budget)
            wait += time.monotonic() - queued
            if not acquired:
                outcome = "queue_timeout"
                raise TimeoutError("模型并发已满，排队超时")
            try:
                remaining(deadline)
                attempts += 1
                for piece in request(deadline):
                    remaining(deadline)
                    if not piece:
                        continue
                    if first is None:
                        first = time.monotonic() - start
                    yield piece
                remaining(deadline)
                outcome = "ok" if first is not None else "empty"
                return
            except (httpx.HTTPStatusError, httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # 仅连接建立失败或明确限流时重试，读写中断不能重放。
                retry_after = 0.0
                if isinstance(exc, httpx.HTTPStatusError):
                    if exc.response.status_code != 429:
                        raise
                    limited += 1
                    retry_after = _retry_after(exc.response.headers.get("Retry-After", ""))
                if first is not None or attempts > retries:
                    raise
                delay = max(config.llm_retry_backoff() * 2 ** (attempts - 1), retry_after)
                if delay >= remaining(deadline):
                    raise
            finally:
                _release()
            before = time.monotonic()
            time.sleep(delay)
            backoff += time.monotonic() - before
    except (TimeoutError, httpx.TimeoutException):
        if outcome != "queue_timeout":
            outcome = "timeout"
        raise
    except httpx.HTTPStatusError as exc:
        outcome = f"http_{exc.response.status_code}"
        raise
    except Exception as exc:
        outcome = type(exc).__name__
        raise
    finally:
        _logger.info(json.dumps({
            "event": "llm_timing", "stream": stream, "outcome": outcome,
            "wait_ms": round(wait * 1000), "backoff_ms": round(backoff * 1000),
            "first_token_ms": None if first is None else round(first * 1000),
            "total_ms": round((time.monotonic() - start) * 1000),
            "attempts": attempts, "retries": max(0, attempts - 1), "rate_limited": limited,
        }))
