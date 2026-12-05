# -*- coding: utf-8 -*-
"""空教室查询工具。"""
from __future__ import annotations

from agent.tools import ToolResult


def get_classroom(building: str, timeout: float) -> ToolResult:
    """查询指定楼栋的空教室。

    Args:
        building: 楼栋名称。
        timeout: 超时秒数。

    Returns:
        工具统一结果，data 中包含可用教室列表。

    Raises:
        TimeoutError: 调用超时。
        NotImplementedError: 骨架阶段尚未实现。
    """
    # TODO: 待实现
    raise NotImplementedError
