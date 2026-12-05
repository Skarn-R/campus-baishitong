# -*- coding: utf-8 -*-
"""工具层：函数注册与统一分发。

工具由大模型通过 function calling 选择；每个工具都必须带超时与降级。
"""
from __future__ import annotations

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
"""工具名到实现模块的映射。"""


def call_tool(name: str, params: dict[str, Any], timeout: float) -> ToolResult:
    """按名称调用工具。

    Args:
        name: 工具名，取值见 TOOL_MODULES。
        params: 工具参数。
        timeout: 超时秒数。

    Returns:
        结构化结果与一句话摘要。

    Raises:
        KeyError: 工具名不存在。
        TimeoutError: 工具调用超时。
        NotImplementedError: 骨架阶段尚未实现。
    """
    # TODO: 待实现
    raise NotImplementedError
