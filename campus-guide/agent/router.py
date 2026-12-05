# -*- coding: utf-8 -*-
"""意图路由。

把用户问题分到 qa / procedure / chitchat / invalid 四个处理分支。
"""
from __future__ import annotations

from typing import Literal, TypedDict

from agent.llm import LLMClient

Route = Literal["qa", "procedure", "chitchat", "invalid"]


class RouteResult(TypedDict):
    """路由结果。"""

    route: Route
    confidence: float
    matter: str | None
    reason: str


class IntentRouter:
    """基于规则与模型的意图路由器。"""

    def __init__(self, llm: LLMClient) -> None:
        """保存模型客户端。

        Args:
            llm: 用于分类的模型客户端。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def route(self, query: str) -> RouteResult:
        """判断问题应走哪条处理分支。

        Args:
            query: 用户原始问题。

        Returns:
            路由类别、置信度、匹配到的办事事项与理由。

        Raises:
            ValueError: query 为空。
            RuntimeError: 分类模型不可用。
        """
        # TODO: 待实现
        raise NotImplementedError
