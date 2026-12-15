# -*- coding: utf-8 -*-
"""运维接口：健康检查、反馈、运行状态。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

import config
from agent.api.common import API_VERSION, get_state, knowledge_service, recent_latencies
from agent.api.models import (
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    StatsResponse,
)
from agent.feedback import save_feedback

router = APIRouter(tags=["运维"])


@router.get(
    "/api/health",
    response_model=HealthResponse,
    summary="健康检查",
)
def health() -> HealthResponse:
    """返回服务存活状态。

    Returns:
        服务状态与版本号。
    """
    return HealthResponse(status="ok", version=API_VERSION)


@router.post(
    "/api/feedback",
    response_model=FeedbackResponse,
    summary="用户反馈",
)
def feedback(req: FeedbackRequest) -> FeedbackResponse:
    """记录用户对回答的评价，每个 msg_id 只保存最新一条。"""
    if not req.msg_id.strip():
        raise HTTPException(status_code=422, detail="msg_id 不能为空")
    save_feedback(req.msg_id, req.rating, req.comment)
    return FeedbackResponse(ok=True)


@router.get(
    "/api/stats",
    response_model=StatsResponse,
    summary="运行状态",
)
def stats() -> StatsResponse:
    """返回知识库与运行状态。"""
    state = get_state()
    meta = knowledge_service().public_manifest()
    llm = state["llm"]
    recent = recent_latencies(50)
    return StatsResponse(
        docs=len(meta.get("docs", [])),
        chunks=len(state["chunks"]),
        built_at=meta.get("built_at"),
        llm=llm is not None,
        model=config.llm_model() if llm is not None else None,
        avg_latency_ms=int(sum(recent) / len(recent)) if recent else None,
    )
