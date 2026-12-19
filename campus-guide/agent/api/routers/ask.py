# -*- coding: utf-8 -*-
"""问答接口：`POST /api/ask`（完整 JSON 与 SSE 流式）。"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from starlette.types import Send
from fastapi.responses import StreamingResponse

import config
from agent.api import common
from agent.api.ask_sessions import AskStream, AskStreams
from agent.api.common import sse
from agent.api.models import AskCancelRequest, AskCancelResponse, AskRequest, AskResponse
from agent.api.smart_runtime import smart_runtime
from agent.llm_guard import RetryNotice
from agent.qa.engine import QAInput, run_qa
from agent.qa.response import final_payload, to_response, unavailable_response

router = APIRouter(tags=["问答"])

Event = tuple[str, Any]

# /api/ask 限流（令牌桶，20 次/分钟/IP）；代码固定值，不通过 .env 配置
ASK_RATE_MAX_TOKENS = 20
ASK_RATE_WINDOW_SECONDS = 60.0
_ASK_BUCKETS: dict[str, tuple[float, int]] = {}  # IP -> (last_refill, tokens)
_ASK_LOCK = threading.Lock()


def check_ask_rate(ip: str) -> None:
    """令牌桶限流：每 IP 20 次/分钟。

    Raises:
        HTTPException: 429 令牌不足。
    """
    now = time.time()
    max_tokens = ASK_RATE_MAX_TOKENS
    refill_rate = max_tokens / ASK_RATE_WINDOW_SECONDS  # 每秒补充速率
    with _ASK_LOCK:
        last, tokens = _ASK_BUCKETS.get(ip, (now, max_tokens))
        elapsed = now - last
        tokens = min(max_tokens, tokens + elapsed * refill_rate)
        if tokens < 1:
            raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        _ASK_BUCKETS[ip] = (now, tokens - 1)


async def _events(
    inp: QAInput, request: Request, msg_id: str, on_retry: RetryNotice | None = None,
) -> AsyncGenerator[Event, None]:
    """运行引擎并把最终结果转成 AskResponse；运行统计在此记录。"""
    started = time.time()
    async with smart_runtime(getattr(request.app.state, "smart_runtime", None)) as runtime:
        async with aclosing(run_qa(inp, runtime, msg_id=msg_id, on_retry=on_retry)) as events:
            async for event, payload in events:
                if event == "final":
                    common.record_latency(started)
                    payload = to_response(payload)
                yield event, payload


def _streams(request: Request) -> AskStreams:
    registry = getattr(request.app.state, "ask_streams", None)
    if registry is None:
        registry = request.app.state.ask_streams = AskStreams()
    return registry


class AskStreamingResponse(StreamingResponse):
    async def stream_response(self, send: Send) -> None:
        # 即使断开发生在写出事件期间，也要关闭挂起在 yield 的迭代器。
        async with aclosing(self.body_iterator):
            await super().stream_response(send)


async def _stream(inp: QAInput, request: Request) -> AsyncGenerator[str, None]:
    with _streams(request).track() as control:
        async with aclosing(_stream_events(inp, request, control)) as events:
            async for event in events:
                yield event


async def _stream_events(
    inp: QAInput, request: Request, control: AskStream,
) -> AsyncGenerator[str, None]:
    """有界队列在等待业务事件期间发送心跳，并将取消传递到异步模型连接。

    事件顺序：meta、progress/delta/clarification、final。任何未预期异常都以
    final（unavailable）收尾，不直接断流。
    """
    msg_id = f"m_{uuid.uuid4().hex[:12]}"
    events: asyncio.Queue[Event | None] = asyncio.Queue(maxsize=16)
    final_seen = False

    async def retry(attempt: int, delay: float) -> None:
        await events.put(("retry", {"attempt": attempt, "delay_ms": round(delay * 1000)}))

    async def produce() -> None:
        sent_final = False
        try:
            async with aclosing(_events(inp, request, msg_id, retry)) as source:
                async for event in source:
                    sent_final = sent_final or event[0] == "final"
                    await events.put(event)
        except Exception as exc:  # noqa: BLE001 取消异常不在此捕获
            common.log_event(logging.ERROR, "ask_stream_failed", error=type(exc).__name__)
            if not sent_final:
                await events.put(("final", unavailable_response(msg_id)))
                sent_final = True
        if not sent_final:
            await events.put(("final", unavailable_response(msg_id)))
        await events.put(None)

    yield sse("meta", {"msg_id": msg_id, "request_id": control.request_id, "cancel_token": control.token})
    worker = asyncio.create_task(produce())
    pending = asyncio.create_task(events.get())
    cancel = asyncio.create_task(control.cancelled.wait())
    started = time.monotonic()
    try:
        while True:
            done, _ = await asyncio.wait([pending, cancel], timeout=config.sse_heartbeat_interval(),
                                         return_when=asyncio.FIRST_COMPLETED)
            if control.cancelled.is_set():
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
                yield sse("cancelled", {"status": "cancelled"})
                return
            if pending not in done:
                yield sse("heartbeat", {"elapsed_ms": round((time.monotonic() - started) * 1000)})
                continue
            item = pending.result()
            pending = asyncio.create_task(events.get())
            if item is None:
                return
            event, payload = item
            if event == "final":
                final_seen = True
                control.finished = True
                control.result_status = payload.result_status
                payload = final_payload(payload)
            yield sse(event, payload)
            if final_seen:
                return
    except Exception as exc:  # noqa: BLE001 序列化等意外错误同样以 final 收尾
        common.log_event(logging.ERROR, "ask_stream_failed", error=type(exc).__name__)
        if not final_seen:
            control.finished = True
            control.result_status = "unavailable"
            yield sse("final", final_payload(unavailable_response(msg_id)))
    finally:
        tasks = [worker, pending, cancel]
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        await asyncio.shield(asyncio.gather(*tasks, return_exceptions=True))


@router.post(
    "/api/ask",
    response_model=AskResponse,
    summary="问答主入口",
)
async def ask(req: AskRequest, request: Request) -> Any:
    """工具调用式问答：模型自主检索，逐句核验后输出。

    `stream=true` 时返回 `text/event-stream`，事件依次为
    meta、progress/delta/clarification（多次）、final；`stream=false` 返回完整 JSON。
    """
    ip = request.client.host if request.client else "unknown"
    check_ask_rate(ip)

    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="query 不能为空")

    inp = QAInput(query=query, history=list(req.history))
    if req.stream:
        return AskStreamingResponse(
            _stream(inp, request),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    msg_id = f"m_{uuid.uuid4().hex[:12]}"
    try:
        async with aclosing(_events(inp, request, msg_id)) as events:
            async for event, payload in events:
                if event == "final":
                    return payload
    except Exception as exc:  # noqa: BLE001 非流式同样不返回 500
        common.log_event(logging.ERROR, "ask_failed", error=type(exc).__name__)
    return unavailable_response(msg_id)


@router.post("/api/ask/{request_id}/cancel", response_model=AskCancelResponse, summary="停止流式智能问答")
async def cancel_ask(request_id: str, body: AskCancelRequest, request: Request) -> AskCancelResponse:
    status = _streams(request).cancel(request_id, body.token)
    if status is None:
        raise HTTPException(status_code=404, detail="未找到可取消的问答请求")
    return AskCancelResponse(status=status)
