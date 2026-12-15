# -*- coding: utf-8 -*-
"""问答接口：`POST /api/ask`（完整 JSON 与 SSE 流式）。"""
from __future__ import annotations

import logging
import asyncio
import threading
import time
import uuid
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing, nullcontext
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool
from starlette.types import Send

import config
from agent.api import common
from agent.api.ask_sessions import AskStream, AskStreams
from agent.api.ask_flow import (
    _state,
    finalize_answer,
    generation_source_of,
    plan_ask,
    problems_out,
    sse,
)
from agent.api.models import AskCancelRequest, AskCancelResponse, AskRequest, AskResponse, Confidence
from agent.api.smart import Event, run_smart
from agent.api.smart_runtime import smart_runtime
from agent.llm_guard import RetryNotice
from retrieval.cite import CitationProblem

router = APIRouter(tags=["问答"])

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


def _legacy(query: str, ablation: str | None, msg_id: str) -> Iterator[Event]:
    started = time.time()
    route_name, hits, early, extras = plan_ask(query, ablation)
    yield "meta", {"msg_id": msg_id, "route": route_name}
    citations = []
    problems: list[CitationProblem] = []
    generation_source: Literal["none", "llm", "extractive", "direct"] = "none"
    if early is not None:
        answer, confidence = early
        yield "delta", {"text": answer}
    else:
        service = _state()["service"]
        live = getattr(service, "live", None)
        if callable(live):
            valid = live([hit["chunk_id"] for hit in hits])
            if any(hit["chunk_id"] not in valid for hit in hits):
                answer = "资料在回答期间发生变更，请重新查询。"
                yield "delta", {"text": answer}
                yield "final", AskResponse(msg_id=msg_id, route=route_name, answer=answer,
                                           confidence=Confidence(level="low", reason="资料状态已变化"))
                return
        generation_started = time.perf_counter()
        streamed = _state()["generator"].stream(
            query,
            hits,
            allow_empty=(ablation == "no_retrieval"),
            subqueries=extras.get("subqueries"),
            missing_subqueries=extras.get("missing_subqueries"),
            require_citations=(ablation != "no_cite"),
            subquery_sources=extras.get("subquery_sources"),
        )
        for piece in streamed:
            yield "delta", {"text": piece}
        generation_ms = int((time.perf_counter() - generation_started) * 1000)
        generation_source = generation_source_of(streamed, ablation)
        verification_started = time.perf_counter()
        answer, confidence, problems, citations = finalize_answer(streamed, hits, ablation)
        if callable(live) and hits:
            valid = live([hit["chunk_id"] for hit in hits])
            if len(valid) != len({hit["chunk_id"] for hit in hits}):
                answer, citations = "资料在回答期间发生变更，请重新查询。", []
                confidence = Confidence(level="low", reason="资料状态已变化")
        verification_ms = int((time.perf_counter() - verification_started) * 1000)
        common.log_event(logging.INFO, "ask_phase_timing", generation_ms=generation_ms, verification_ms=verification_ms)
    response = AskResponse(
        msg_id=msg_id,
        model_calls=int(early is None and _state().get("llm") is not None),
        route=route_name,  # type: ignore[arg-type]
        answer=answer,
        citations=citations,
        checklist=extras.get("checklist", []),
        steps=extras.get("steps", []),
        matter=extras.get("matter"),
        confidence=confidence,
        followups=extras.get("followups", []),
        problems=problems_out(problems),
        latency_ms=common.record_latency(started),
        generation_source=generation_source,
        ablation=ablation,
    )
    yield "final", response


async def _events(
    req: AskRequest, request: Request, on_retry: RetryNotice | None = None,
) -> AsyncGenerator[Event, None]:
    msg_id = f"m_{uuid.uuid4().hex[:12]}"
    if req.profile == "smart":
        async with smart_runtime(getattr(request.app.state, "smart_runtime", None)) as runtime:
            async with aclosing(run_smart(req, msg_id, runtime, on_retry)) as events:
                async for event in events:
                    yield event
    else:
        legacy = _legacy(req.query, req.ablation, msg_id)
        try:
            async for event in iterate_in_threadpool(legacy):
                yield event
        finally:
            legacy.close()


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


async def _stream(req: AskRequest, request: Request) -> AsyncGenerator[str, None]:
    enhanced = req.profile == "smart" and req.stream_mode == "sentence"
    tracker = _streams(request).track() if enhanced else nullcontext()
    with tracker as control:
        async with aclosing(_stream_events(req, request, control)) as events:
            async for event in events:
                yield event


async def _stream_events(
    req: AskRequest, request: Request, control: AskStream | None,
) -> AsyncGenerator[str, None]:
    """有界队列在等待业务事件期间发送心跳，并将取消传递到异步模型连接。"""
    events: asyncio.Queue[Event | Exception | None] = asyncio.Queue(maxsize=16)

    async def retry(attempt: int, delay: float) -> None:
        await events.put(("retry", {"attempt": attempt, "delay_ms": round(delay * 1000)}))

    async def produce() -> None:
        try:
            async with aclosing(_events(req, request, retry if control else None)) as source:
                async for event in source:
                    await events.put(event)
        except Exception as exc:
            await events.put(exc)
        else:
            await events.put(None)

    worker = asyncio.create_task(produce())
    pending = asyncio.create_task(events.get())
    cancel = asyncio.create_task(control.cancelled.wait()) if control else None
    started = time.monotonic()
    try:
        while True:
            waiting = [pending, cancel] if cancel is not None else [pending]
            done, _ = await asyncio.wait(waiting, timeout=config.sse_heartbeat_interval(),
                                         return_when=asyncio.FIRST_COMPLETED)
            if control and control.cancelled.is_set():
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
                yield sse("cancelled", {"status": "cancelled"})
                return
            if not done:
                if req.profile == "smart" and req.progress:
                    yield sse("heartbeat", {"elapsed_ms": round((time.monotonic() - started) * 1000)})
                else:
                    yield ": keep-alive\n\n"
                continue
            item = pending.result()
            pending = asyncio.create_task(events.get())
            if item is None:
                return
            if isinstance(item, Exception):
                raise item
            event, payload = item
            if event == "meta" and control:
                payload.update(request_id=control.request_id, cancel_token=control.token)
            if event == "progress" and not req.progress:
                continue
            if event == "final":
                if control:
                    control.finished = True
                    control.result_status = payload.result_status
                if payload.citations:
                    yield sse("citations", [entry.model_dump() for entry in payload.citations])
                exclude = {"model_attempts"} if payload.model_attempts is None else None
                payload = payload.model_dump(exclude=exclude)
            yield sse(event, payload)
            if event == "final":
                return
    except Exception as exc:
        common.log_event(logging.ERROR, "ask_stream_failed", ablation=req.ablation, error=type(exc).__name__)
        yield sse("error", {"detail": "生成失败，请重试"})
    finally:
        tasks = [worker, pending]
        if cancel is not None:
            tasks.append(cancel)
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
    """完成路由、检索、生成、引用校验与卡片组装。

    `stream=true` 时返回 `text/event-stream`，事件依次为
    meta、delta（多次）、citations（有已验证引用时）、final；`stream=false` 返回完整 JSON。
    """
    ip = request.client.host if request.client else "unknown"
    check_ask_rate(ip)

    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="query 不能为空")

    req.query = query
    if req.stream:
        return AskStreamingResponse(
            _stream(req, request),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    if req.profile == "legacy":
        result = await run_in_threadpool(_legacy_response, req)
        return JSONResponse(result.model_dump(mode="json", exclude={"model_attempts"}))
    async with aclosing(_events(req, request)) as events:
        async for event, payload in events:
            if event == "final":
                return payload
    raise RuntimeError("未收到完整的问答结果")


def _legacy_response(req: AskRequest) -> AskResponse:
    for event, payload in _legacy(req.query, req.ablation, f"m_{uuid.uuid4().hex[:12]}"):
        if event == "final":
            return payload
    raise RuntimeError("未收到完整的问答结果")


@router.post("/api/ask/{request_id}/cancel", response_model=AskCancelResponse, summary="停止流式智能问答")
async def cancel_ask(request_id: str, body: AskCancelRequest, request: Request) -> AskCancelResponse:
    status = _streams(request).cancel(request_id, body.token)
    if status is None:
        raise HTTPException(status_code=404, detail="未找到可取消的问答请求")
    return AskCancelResponse(status=status)
