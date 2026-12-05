# -*- coding: utf-8 -*-
"""天气工具。"""
from __future__ import annotations

from agent.tools import ToolResult


def get_weather(city: str, timeout: float) -> ToolResult:
    """查询城市未来天气。

    Args:
        city: 城市名。
        timeout: 超时秒数。

    Returns:
        工具统一结果，data 中包含天气字段，summary 为一句人话建议。

    Raises:
        TimeoutError: 调用超时。
        NotImplementedError: 骨架阶段尚未实现。
    """
    # TODO: 待实现
    raise NotImplementedError
