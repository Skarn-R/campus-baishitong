# -*- coding: utf-8 -*-
"""工具接口：`GET /api/tools/{name}`（天气已接通，其余待数据源）。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

import config
from agent.api.models import ToolResponse
from agent.tools import call_tool

router = APIRouter(tags=["工具"])

_TOOL_PARAMS = {
    "weather": ("city",),
    "calendar": ("keyword", "month"),
    "contact": ("dept",),
    "classroom": ("building",),
}


@router.get(
    "/api/tools/{name}",
    response_model=ToolResponse,
    summary="工具调用",
)
def call_tool_endpoint(
    name: str,
    city: str | None = None,
    keyword: str | None = None,
    month: str | None = None,
    dept: str | None = None,
    building: str | None = None,
) -> ToolResponse:
    """按工具名执行查询；当前只接通 Open-Meteo 天气。"""
    values = {
        "city": city,
        "keyword": keyword,
        "month": month,
        "dept": dept,
        "building": building,
    }
    if name not in _TOOL_PARAMS:
        raise HTTPException(status_code=404, detail=f"未知工具：{name}")
    if name != "weather":
        raise HTTPException(status_code=501, detail=f"{name} 工具尚未实现（数据源待确认）")
    params = {key: values[key] for key in _TOOL_PARAMS[name] if values.get(key) is not None}
    if not city:
        raise HTTPException(status_code=422, detail="查询天气必须提供 city 参数，不能默认地点")
    try:
        result = call_tool(name, params, timeout=config.tool_timeout())
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=f"{name} 工具尚未实现") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ToolResponse(**result)
