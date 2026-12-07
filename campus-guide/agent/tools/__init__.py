# -*- coding: utf-8 -*-
"""校园信息工具函数注册与统一分发。"""
from __future__ import annotations

from importlib import import_module
from typing import Any, TypedDict


class ToolResult(TypedDict):
    """工具调用的统一返回结构。"""

    name: str
    data: dict[str, Any]
    summary: str


TOOL_MODULES: dict[str, str] = {
    "weather": "agent.tools.weather",
    "calendar": "agent.tools.calendar",
    "contact": "agent.tools.contact",
    "classroom": "agent.tools.classroom",
}


def call_tool(name: str, params: dict[str, Any], timeout: float = 8.0) -> ToolResult:
    """按名称调用工具，不允许未知参数泄漏到适配器。"""
    module_path = TOOL_MODULES.get(name)
    if not module_path:
        raise KeyError(f"未知工具：{name}")
    module = import_module(module_path)
    function_name = {"weather": "get_weather", "calendar": "get_calendar", "contact": "get_contact", "classroom": "get_classroom"}[name]
    function = getattr(module, function_name)
    try:
        result = function(timeout=timeout, **params)
    except TypeError as exc:
        raise ValueError(f"{name} 工具参数无效：{exc}") from exc
    if not isinstance(result, dict) or not {"name", "data", "summary"} <= result.keys():
        raise RuntimeError(f"{name} 工具返回结构无效")
    return result
