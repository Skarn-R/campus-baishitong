"""模型请求调度：所有客户端共用进程内并发额度，按一次逻辑调用记录指标。"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from email.utils import parsedate_to_datetime

import httpx

import config

_logger = logging.getLogger("campus_guide")
_slots = threading.Condition()
_active = 0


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
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code != 429:
                    raise
                limited += 1
                if first is not None or attempts > retries:
                    raise
                delay = max(config.llm_retry_backoff() * 2 ** (attempts - 1),
                            _retry_after(exc.response.headers.get("Retry-After", "")))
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
    except Exception:
        outcome = "error"
        raise
    finally:
        _logger.info(json.dumps({
            "event": "llm_timing", "stream": stream, "outcome": outcome,
            "wait_ms": round(wait * 1000), "backoff_ms": round(backoff * 1000),
            "first_token_ms": None if first is None else round(first * 1000),
            "total_ms": round((time.monotonic() - start) * 1000),
            "attempts": attempts, "retries": max(0, attempts - 1), "rate_limited": limited,
        }))
