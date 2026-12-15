# -*- coding: utf-8 -*-
"""办事向导接口：事项列表、开始、逐步提交、取消。"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing

from fastapi import APIRouter, Header, HTTPException, Request

from agent.api.common import knowledge_service, sop_engine
from agent.api.models import GuideAsk, GuideGenerate, MatterListResponse, SOPResponse, SOPStartRequest, SOPStepRequest
from agent.api.routers.ask import AskStreamingResponse, _stream_events, _streams, check_ask_rate
from agent.session import SessionState, session_store
from agent.sop.repository import MatterRepository

router = APIRouter(tags=["办事向导"])


def _response(state: SessionState) -> SOPResponse:
    step = state.current
    matter = state.matter
    return SOPResponse(
        session_id=state.session_id, session_token=state.token, revision=state.revision,
        matter_id=matter.id, matter_name=matter.name, labels={s.id: s.label for s in matter.steps},
        current_slot=step.id if step else None, current_step=step.model_dump() if step else None,
        missing_slots=[s.id for s in matter.steps if s.id not in state.answers],
        ask=step.question if step else None, slots=dict(state.answers), generation_id=state.generation_id,
        done=state.status == "completed", status=state.status,
    )


@router.get("/api/matters", response_model=MatterListResponse, summary="办事事项列表")
def list_matters() -> MatterListResponse:
    """返回可启动的办事向导事项，不暴露槽位的用户回答。"""
    matters = []
    for matter in sop_engine().list_matters():
        matters.append({
            "id": matter["id"],
            "name": matter["name"],
            "description": matter["description"],
            "aliases": matter["aliases"],
            "step_count": len(matter["steps"]),
            "draft_notice": "",
            "source_title": "",
        })
    return MatterListResponse(matters=matters)


@router.post("/api/sop/start", response_model=SOPResponse, summary="开始办事向导")
def sop_start(req: SOPStartRequest) -> SOPResponse:
    try:
        with session_store.lock:
            matter = MatterRepository(knowledge_service().database).get(req.matter_id)
            if matter.status != "published":
                raise KeyError(matter.id)
            return _response(session_store.start(matter))
    except KeyError as exc:
        raise HTTPException(404, "事项不存在或已下架") from exc


@router.post("/api/sop/{session_id}/step")
def sop_step(session_id: str, req: SOPStepRequest, x_guide_token: str = Header("")) -> SOPResponse:
    if req.session_id != session_id:
        raise HTTPException(400, "路径和请求体会话标识不一致")
    try:
        with session_store.access(session_id, x_guide_token) as state:
            if req.revision != state.revision:
                raise HTTPException(409, "步骤已更新，请刷新")
            if req.action == "cancel":
                session_store.delete(session_id)
            else:
                state.advance(req.action, req.value, req.step_id)
            return _response(state)
    except KeyError as exc:
        raise HTTPException(404, "会话已结束或已过期") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/api/sop/{session_id}")
def current(session_id: str, x_guide_token: str = Header("")) -> SOPResponse:
    try:
        with session_store.access(session_id, x_guide_token, touch=False) as state:
            return _response(state)
    except KeyError as exc:
        raise HTTPException(404, "会话已结束或已过期") from exc


async def _guide_stream(request: Request, state: SessionState, query: GuideAsk) -> AsyncGenerator[str, None]:
    loop = asyncio.get_running_loop()
    with _streams(request).track() as control:
        with session_store.lock:
            if state.status == "cancelled":
                return
            state.cancel_stream = lambda: loop.call_soon_threadsafe(control.cancelled.set)
        try:
            async with aclosing(_stream_events(query, request, control)) as events:
                async for event in events:
                    if state.status == "cancelled":
                        return
                    yield event
        finally:
            with session_store.lock:
                state.cancel_stream = None
                if state.status == "generating":
                    result = control.result_status or "interrupted"
                    state.status = result if result in ("interrupted", "unavailable") else "completed"


@router.post("/api/sop/{session_id}/generate")
async def generate(session_id: str, body: GuideGenerate, request: Request,
                   x_guide_token: str = Header("")) -> AskStreamingResponse:
    try:
        with session_store.access(session_id, x_guide_token) as state:
            if state.status != "ready" or state.generation_id != body.generation_id:
                raise HTTPException(409, "已提交或尚未完成填写，请勿重复生成")
            check_ask_rate(request.client.host if request.client else "unknown")
            matter = state.matter
            query = GuideAsk(query=matter.name, profile="smart", stream_mode="sentence", stream=True,
                             progress=True, goal=matter.question_goal, keywords=matter.search_keywords,
                             conditions={s.label: state.answers[s.id] for s in matter.steps if state.answers[s.id]})
            state.status = "generating"
    except KeyError as exc:
        raise HTTPException(404, "会话已结束或已过期") from exc
    return AskStreamingResponse(_guide_stream(request, state, query), media_type="text/event-stream",
                                headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/api/sop/{session_id}/cancel")
def sop_cancel(session_id: str, x_guide_token: str = Header("")) -> SOPResponse:
    try:
        with session_store.access(session_id, x_guide_token) as state:
            session_store.delete(session_id)
            return _response(state)
    except KeyError as exc:
        raise HTTPException(404, "会话已结束或已过期") from exc
