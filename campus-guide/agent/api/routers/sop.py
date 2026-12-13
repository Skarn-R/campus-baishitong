# -*- coding: utf-8 -*-
"""办事向导接口：事项列表、开始、逐步提交、取消。"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException

from agent.api.common import sop_engine
from agent.api.models import (
    MatterListResponse,
    SOPResponse,
    SOPStartRequest,
    SOPStepRequest,
)
from agent.session import SessionState, session_store

router = APIRouter(tags=["办事向导"])


def _response(
    session_id: str,
    state: SessionState,
    turn: dict[str, Any],
    status: str = "active",
    message: str = "",
) -> SOPResponse:
    """把状态机的回合结果组装成接口响应。"""
    return SOPResponse(
        session_id=session_id,
        matter_id=turn["matter_id"],
        matter_name=turn["matter_name"],
        ask=turn["ask"],
        current_slot=turn["current_slot"],
        missing_slots=turn["missing_slots"],
        checklist=turn["checklist"],
        steps=turn["steps"],
        office=turn["office"],
        deadline=turn["deadline"],
        done=turn["done"],
        status=status,
        slots=dict(state["slots"]),
        draft_notice=turn["draft_notice"],
        message=message,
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
            "draft_notice": matter["draft_notice"],
            "source_title": matter["source_title"],
        })
    return MatterListResponse(matters=matters)


@router.post("/api/sop/start", response_model=SOPResponse, summary="开始办事向导")
def sop_start(req: SOPStartRequest) -> SOPResponse:
    """创建会话并返回第一个槽位问题。"""
    session_id = req.session_id or f"s_{uuid.uuid4().hex[:12]}"
    try:
        matter = sop_engine().get(req.matter_id)
        turn = sop_engine().start(req.matter_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="事项不存在") from exc
    state: SessionState = {
        "session_id": session_id,
        "route": "procedure",
        "matter_id": matter["id"],
        "slots": {},
        "history": [],
        "current_slot": turn["current_slot"],
        "status": "active",
    }
    session_store.save(session_id, state)
    return _response(session_id, state, turn)


@router.post("/api/sop/{session_id}/step", response_model=SOPResponse, summary="提交向导槽位")
def sop_step(session_id: str, req: SOPStepRequest) -> SOPResponse:
    """提交当前问题的回答；支持“上一步”“重来”“取消/换话题”。"""
    if req.session_id != session_id:
        raise HTTPException(status_code=400, detail="路径和请求体 session_id 不一致")
    state = session_store.get(session_id)
    if not state or state.get("status") != "active":
        raise HTTPException(status_code=404, detail="向导会话不存在或已结束")
    command = req.value.strip()
    if command in {"取消", "退出", "不办了"}:
        matter = sop_engine().get(state["matter_id"] or "")
        session_store.delete(session_id)
        turn = sop_engine().start(matter["id"])
        return _response(session_id, {**state, "status": "cancelled"}, turn, status="cancelled", message="向导已取消")
    if command in {"重来", "重新开始"}:
        turn = sop_engine().start(state["matter_id"] or "")
        state["slots"] = {}
        state["history"] = []
        state["current_slot"] = turn["current_slot"]
        session_store.save(session_id, state)
        return _response(session_id, state, turn, message="已清空此前回答，从头开始。")
    if command in {"换话题", "回到对话"}:
        matter = sop_engine().get(state["matter_id"] or "")
        session_store.delete(session_id)
        turn = sop_engine().start(matter["id"])
        return _response(session_id, {**state, "status": "cancelled"}, turn, status="cancelled", message="已退出向导，可以在对话页继续提问。")
    try:
        if command in {"上一步", "返回上一步"}:
            turn = sop_engine().back(state)
        else:
            if not state.get("current_slot"):
                raise ValueError("该向导已经完成")
            turn = sop_engine().step(state, state["current_slot"], req.value)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if turn["done"]:
        state["status"] = "completed"
    session_store.save(session_id, state)
    return _response(session_id, state, turn, status=state["status"])


@router.post("/api/sop/{session_id}/cancel", response_model=SOPResponse, summary="取消办事向导")
def sop_cancel(session_id: str) -> SOPResponse:
    """结束并删除向导会话。"""
    state = session_store.get(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="向导会话不存在")
    matter = sop_engine().get(state["matter_id"] or "")
    session_store.delete(session_id)
    turn = sop_engine().start(matter["id"])
    return _response(session_id, {**state, "status": "cancelled"}, turn, status="cancelled", message="向导已取消")
