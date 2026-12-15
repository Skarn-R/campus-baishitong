"""检查缺失字段，限制补查工具和作用域。"""
import json
from pathlib import Path
import re

from pydantic import BaseModel, ConfigDict, Field

from agent.evidence import TaskEvidence
from agent.llm import ChatMessage
from agent.query_planner import Query

PROMPT = (Path(__file__).resolve().parents[2] / "prompts/evidence_review.txt").read_text(encoding="utf-8")
_FIELDS = {"time": r"\d[:年月日时天周]|时间|期限", "materials": "材料|提交|复印|证明|携带|附",
           "location": "地点|地址|楼|室|中心|处|科|窗口|旁", "amount": "元|免费",
           "approval": "审|批|签字", "procedure": "步骤|程序|申请|办理|提交|登录"}


class Adjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task: int = Field(ge=1, le=10)
    queries: list[Query] = Field(default_factory=list, max_length=3)
    subject: Query | None = None
    evidence: list[int] = Field(default_factory=list, max_length=10)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adjustments: list[Adjustment] = Field(default_factory=list, max_length=10)


def gaps(group: TaskEvidence) -> list[str]:
    if group.task.need_clarification or group.missing_amount:
        return []
    if not group.hits:
        return ["未定位到相关条款"]
    text = "\n".join(h["text"] for h in group.hits)
    missing = [f for f in group.task.requested_fields if f in _FIELDS and not re.search(_FIELDS[f], text)]
    if group.task.intent == "enumeration" and (not group.items or
            group.declared_total and len(group.items) != group.declared_total):
        missing.append("项目范围或数量")
    if group.task.intent == "overview" and re.search(r"月\d{1,2}日|截止|受理时间", text):
        missing.append("当前受理时间")
    if group.task.intent in {"comparison", "eligibility", "temporal", "recommendation"}:
        missing.append("核对适用对象、条件及更新通知")
    return missing


def review_messages(query: str, groups: list[TaskEvidence]) -> list[ChatMessage]:
    tasks = [{"task": i, "topic": g.task.topic, "user_facts": g.task.user_facts,
              "queries": g.task.search_queries, "gaps": gaps(g),
              "excerpts": [h["text"][:350] for h in g.hits[:5]]}
             for i, g in enumerate(groups, 1) if gaps(g)]
    return [{"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps({"question": query, "tasks": tasks}, ensure_ascii=False)}]
