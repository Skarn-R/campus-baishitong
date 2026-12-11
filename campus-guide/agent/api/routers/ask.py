# -*- coding: utf-8 -*-
"""问答接口：`POST /api/ask`（完整 JSON 与 SSE 流式）。"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from agent.api import common
from agent.api.ask_flow import (
    _state,
    build_citations,
    generation_source_of,
    grade,
    plan_ask,
    problems_out,
    sse,
)
from agent.api.models import AskRequest, AskResponse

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


def _stream(query: str, ablation: str | None = None) -> Any:
    """SSE 事件流：meta → citations → delta* → final（出错时为 error）。"""
    started = time.time()
    msg_id = f"m_{uuid.uuid4().hex[:12]}"
    try:
        route_name, hits, early, extras = plan_ask(query, ablation)
        yield sse("meta", {"msg_id": msg_id, "route": route_name})
        citations = build_citations(hits)
        problems: list[dict[str, str]] = []
        generation_source: Literal["none", "llm", "extractive", "direct"] = "none"
        if early is not None:
            answer, confidence = early
            yield sse("delta", {"text": answer})
            citations = []
        else:
            yield sse("citations", [item.model_dump() for item in citations])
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
                yield sse("delta", {"text": piece})
            generation_ms = int((time.perf_counter() - generation_started) * 1000)
            answer = streamed.result["answer"]
            generation_source = generation_source_of(streamed, ablation)
            verification_started = time.perf_counter()
            confidence, problems = grade(streamed, hits, ablation)
            verification_ms = int((time.perf_counter() - verification_started) * 1000)
            common.log_event(logging.INFO, "ask_phase_timing", generation_ms=generation_ms, verification_ms=verification_ms)
        response = AskResponse(
            msg_id=msg_id,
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
        yield sse("final", response.model_dump())
    except Exception as exc:  # noqa: BLE001
        common.log_event(logging.ERROR, "ask_stream_failed", ablation=ablation, error=type(exc).__name__)
        yield sse("error", {"detail": "生成失败，请重试"})


@router.post(
    "/api/ask",
    response_model=AskResponse,
    summary="问答主入口",
)
def ask(req: AskRequest, request: Request) -> Any:
    """完成路由、检索、生成、引用校验与卡片组装。

    `stream=true` 时返回 `text/event-stream`，事件依次为
    meta、citations、delta（多次）、final；`stream=false` 返回完整 JSON。
    """
    ip = request.client.host if request.client else "unknown"
    check_ask_rate(ip)

    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="query 不能为空")

    if req.stream:
        return StreamingResponse(
            _stream(query, req.ablation),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    started = time.time()
    route_name, hits, early, extras = plan_ask(query, req.ablation)
    problems: list[dict[str, str]] = []
    generation_source: Literal["none", "llm", "extractive", "direct"] = "none"
    if early is not None:
        answer, confidence = early
        citations = []
    else:
        generation_started = time.perf_counter()
        streamed = _state()["generator"].stream(
            query,
            hits,
            allow_empty=(req.ablation == "no_retrieval"),
            subqueries=extras.get("subqueries"),
            missing_subqueries=extras.get("missing_subqueries"),
            require_citations=(req.ablation != "no_cite"),
            subquery_sources=extras.get("subquery_sources"),
        )
        for _ in streamed:
            pass
        generation_ms = int((time.perf_counter() - generation_started) * 1000)
        answer = streamed.result["answer"]
        generation_source = generation_source_of(streamed, req.ablation)
        verification_started = time.perf_counter()
        confidence, problems = grade(streamed, hits, req.ablation)
        verification_ms = int((time.perf_counter() - verification_started) * 1000)
        common.log_event(logging.INFO, "ask_phase_timing", generation_ms=generation_ms, verification_ms=verification_ms)
        citations = build_citations(hits)
    return AskResponse(
        msg_id=f"m_{uuid.uuid4().hex[:12]}",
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
        ablation=req.ablation,
    )
