# -*- coding: utf-8 -*-
"""QAResult 到 API 响应的映射。"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from agent.qa.engine import QAResult

if TYPE_CHECKING:  # 运行时导入 agent.api 会加载全部路由并造成循环导入，改为函数内延迟导入
    from agent.api.models import AskResponse

UNAVAILABLE_ANSWER = "AI 智能问答暂时不可用，请重试或切换到资料检索。"


def to_response(result: QAResult) -> "AskResponse":
    """引擎结果转为 AskResponse；字段由 Pydantic 校验。"""
    from agent.api.models import AskResponse

    return AskResponse.model_validate(result.to_dict())


def unavailable_response(msg_id: str, latency_ms: int = 0) -> "AskResponse":
    """未预期异常时的兜底响应：状态 unavailable，不暴露内部错误。"""
    from agent.api.models import AskResponse

    return AskResponse(
        msg_id=msg_id, answer=UNAVAILABLE_ANSWER, result_status="unavailable",
        confidence={"level": "low", "score": 0.3, "reason": "问答服务暂时不可用"},
        latency_ms=latency_ms,
    )


def final_payload(response: "AskResponse") -> dict[str, Any]:
    return response.model_dump(mode="json")
