"""向导生成：由已确认的事项和条件直接构造 GuideSpec，交给问答引擎，不再调用规划模型。

办理条件只存在于本次请求的内存中，不写日志或数据库。
"""
from typing import Any

from agent.qa.engine import GuideSpec, QAInput


def guide_spec(matter: Any, answers: dict[str, str]) -> GuideSpec:
    """matter 为已发布事项配置；answers 为 槽位 id -> 用户回答。"""
    conditions = {step.label: answers[step.id] for step in matter.steps if answers.get(step.id)}
    return GuideSpec(
        matter_id=matter.id, name=matter.name, goal=matter.question_goal,
        keywords=list(matter.search_keywords), conditions=conditions,
    )


def guide_input(matter: Any, answers: dict[str, str]) -> QAInput:
    return QAInput(query=matter.name, guide=guide_spec(matter, answers))
