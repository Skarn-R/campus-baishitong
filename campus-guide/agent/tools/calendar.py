# -*- coding: utf-8 -*-
"""校历工具。"""
from __future__ import annotations

from agent.tools import ToolResult


def get_calendar(
    keyword: str | None,
    month: str | None,
    timeout: float,
) -> ToolResult:
    """查询校历节点。

    Args:
        keyword: 节点关键词，如“考试”“放假”。
        month: 月份过滤条件。
        timeout: 超时秒数。

    Returns:
        工具统一结果，data 中包含校历节点列表。

    Raises:
        TimeoutError: 调用超时。
        NotImplementedError: 骨架阶段尚未实现。
    """
    # TODO: 待实现
    raise NotImplementedError
