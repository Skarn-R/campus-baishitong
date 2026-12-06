# -*- coding: utf-8 -*-
"""意图路由。"""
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


_INVALID_WORDS = ("查成绩", "我的成绩", "代写", "代考", "作弊", "身份证号", "密码")
_CHITCHAT_WORDS = ("你好", "您好", "谢谢", "在吗", "嗨", "hello", "hi")
_MATTER_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("差旅费报销", ("报销", "报账", "差旅", "出差", "发票", "住宿费")),
    ("校园卡补办", ("校园卡", "饭卡", "丢卡", "补卡", "挂失")),
    ("缓考申请", ("缓考", "补考", "请假", "缓修")),
]


class IntentRouter:
    """基于规则的意图路由器。"""

    def __init__(self, llm: LLMClient | None = None) -> None:
        """保存模型客户端；当前规则路由不依赖模型。"""
        self.llm = llm

    def route(self, query: str) -> RouteResult:
        """判断问题应走哪条处理分支。"""
        text = (query or "").strip()
        lower = text.lower()
        if any(word in lower for word in _INVALID_WORDS):
            return {
                "route": "invalid",
                "confidence": 0.95,
                "matter": None,
                "reason": "涉及隐私、代写或违规内容",
            }
        if lower in _CHITCHAT_WORDS or (len(text) <= 3 and any(word in lower for word in _CHITCHAT_WORDS)):
            return {
                "route": "chitchat",
                "confidence": 0.9,
                "matter": None,
                "reason": "问候或闲聊",
            }
        for matter, keywords in _MATTER_KEYWORDS:
            if any(keyword in text for keyword in keywords):
                return {
                    "route": "procedure",
                    "confidence": 0.85,
                    "matter": matter,
                    "reason": f"命中事项关键词：{matter}",
                }
        if any(word in text for word in ("怎么办", "流程", "材料", "申请")):
            return {
                "route": "procedure",
                "confidence": 0.7,
                "matter": None,
                "reason": "询问办事流程",
            }
        return {
            "route": "qa",
            "confidence": 0.75,
            "matter": None,
            "reason": "事实型知识问答",
        }
