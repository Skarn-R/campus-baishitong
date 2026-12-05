# -*- coding: utf-8 -*-
"""常用电话与办公地点工具。"""
from __future__ import annotations

from agent.tools import ToolResult


def get_contact(dept: str, timeout: float) -> ToolResult:
    """按部门查询办公地点与电话。

    Args:
        dept: 部门名称或关键词。
        timeout: 超时秒数。

    Returns:
        工具统一结果，data 中包含部门、窗口、电话与办公时间。

    Raises:
        TimeoutError: 调用超时。
        NotImplementedError: 骨架阶段尚未实现。
    """
    # TODO: 待实现
    raise NotImplementedError
