"""将自然语言转成有限的检索任务，事项入口始终由本地配置决定。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

import config
from agent.llm import ChatMessage, LLMClient
from agent.sop.engine import SOPEngine

FieldName = Literal["amount", "time", "materials", "location", "approval", "procedure", "other"]
Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
PROMPT = (Path(__file__).resolve().parents[1] / "prompts/planner.txt").read_text(encoding="utf-8")
BROAD_REIMBURSEMENT = "你想咨询差旅费报销，还是其他费用报销？"
OTHER_EXPENSE = re.compile("医疗|医药|采购|其他费用")


class QueryTask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    topic: str = Field(min_length=1, max_length=60)
    search_queries: list[Query] = Field(min_length=1, max_length=4)
    requested_fields: list[FieldName] = Field(default_factory=list, max_length=7)
    matter_id: str | None = None
    need_clarification: bool = False


class QueryPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[QueryTask] = Field(min_length=1, max_length=10)
    overflow: bool = False


def requested_fields(query: str) -> list[FieldName]:
    patterns: dict[FieldName, str] = {
        "amount": r"多少钱|多少元|金额|工本费多少|费用是多少",
        "time": r"多久|时间|几[日天点时]|何时|时限|什么时候|多少天|期限|截止",
        "materials": r"证件|材料|证明|带什么|票据",
        "location": r"地点|哪里|哪儿|何处|去哪|在哪|哪个窗口",
        "approval": r"谁批|谁审|审批人|谁.*批准|找谁签",
        "procedure": r"流程|怎么办|怎么申请|如何办理",
    }
    return [field for field, pattern in patterns.items() if re.search(pattern, query)]


def broad_reimbursement(query: str) -> bool:
    return bool(re.search("报销|报账", query)) and not re.search(
        "出差|差旅|住宿|交通|机票|火车|医疗|医药|采购|其他费用|发票|票据|窗口", query
    ) and not requested_fields(query)


def reimbursement_clause(query: str) -> str:
    """仅在能定位到唯一报销分句时纠正规划，防止把其他事项的字段套给报销。"""
    clauses = re.split(r"[，,。！？!?；;]|并且|以及|同时|另外", query)
    matches = [part for part in clauses if re.search("报销|报账", part)]
    return matches[0] if len(matches) == 1 else ""


def with_search_terms(task: QueryTask, engine: SOPEngine) -> QueryTask:
    """保留第一条原始表达，余下预算优先给办事字段的短检索词。"""
    if task.matter_id and not task.need_clarification:
        terms = engine.get(task.matter_id)["search_terms"]
        hints = [terms[field] for field in task.requested_fields if field in terms]
        queries = [task.search_queries[0], *hints, *task.search_queries[1:]]
        task.search_queries = list(dict.fromkeys(queries))[:config.smart_max_queries()]
    return task


def local_task(query: str, engine: SOPEngine) -> QueryTask:
    """简单查询保留原句，超过短检索词上限的输入交给规划器。"""
    matter = None if OTHER_EXPENSE.search(query) else engine.find(query)
    clarify = broad_reimbursement(query)
    topic = matter["name"] if matter else query[:60]
    if clarify:
        topic = "报销咨询"
    task = QueryTask(
        topic=topic, search_queries=[query[:100]], requested_fields=requested_fields(query),
        matter_id=matter["id"] if matter and not clarify else None, need_clarification=clarify,
    )
    return with_search_terms(task, engine)


def needs_planning(query: str, engine: SOPEngine) -> bool:
    return len(query) > 100 or len(engine.matches(query)) > 1 or bool(
        re.search(r"以及|并且|同时|分别|还有|另外|哪些事项|又想|还想|还要|[；;]|[？?].+", query)
    )


def explicit_tasks(query: str, engine: SOPEngine) -> list[QueryTask]:
    """只接受能独立识别为不同事项的显式分句。"""
    parts = re.split(r"[，,。！？!?；;]*\s*(?:并且|以及|另外|[；;])\s*", query)
    if len(parts) < 2 or any(not part.strip() or len(part) > 100 for part in parts):
        return []
    tasks = []
    identities = set()
    for part in parts:
        task = local_task(part, engine)
        matches = engine.matches(part)
        identity = task.matter_id or ("报销咨询" if task.need_clarification else None)
        if len(matches) != 1 or not identity or identity in identities:
            return []
        tasks.append(task)
        identities.add(identity)
    return tasks


def build_plan(llm: LLMClient, query: str, engine: SOPEngine, context: dict) -> QueryPlan:
    return parse_plan(llm.chat(plan_messages(query, engine, context), 0.0), query, engine, context)


def plan_messages(query: str, engine: SOPEngine, context: dict) -> list[ChatMessage]:
    catalog = {m["id"]: m["name"] for m in engine.list_matters()}
    payload = {"question": query, "context": context, "matters": catalog,
               "max_tasks": config.smart_max_tasks(), "max_queries": config.smart_max_queries()}
    return [{"role": "system", "content": PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]


def parse_plan(raw: str, query: str, engine: SOPEngine, context: dict) -> QueryPlan:
    catalog = {m["id"] for m in engine.list_matters()}
    if not isinstance(raw, str) or not raw.strip():
        raise RuntimeError("规划服务未返回内容")
    plan = QueryPlan.model_validate_json(raw.strip().removeprefix("```json").removesuffix("```").strip())
    if plan.overflow or len(plan.tasks) > config.smart_max_tasks():
        plan.overflow = True
        return plan
    mentioned = engine.matches(query)
    if len(plan.tasks) < len(mentioned) or len({t.topic for t in plan.tasks}) != len(plan.tasks):
        raise ValueError("规划遗漏或重复事项")
    if any(task.matter_id and task.matter_id not in catalog for task in plan.tasks):
        raise ValueError("未知事项")
    # 单事项弱命中允许改写检索词，不允许规划器凭空增加其他办事流程。
    if len(mentioned) == 1 and not context and not needs_planning(query, engine):
        if any(task.matter_id and task.matter_id != mentioned[0]["id"] for task in plan.tasks):
            raise ValueError("规划包含无关事项")
    clause = reimbursement_clause(query)
    for index, task in enumerate(plan.tasks):
        task.search_queries = list(dict.fromkeys(task.search_queries))[:config.smart_max_queries()]
        if len(plan.tasks) == 1:
            task.requested_fields = list(dict.fromkeys(task.requested_fields + requested_fields(query)))
        if clause and re.search("报销|报账", task.topic) and not context:
            if OTHER_EXPENSE.search(clause):
                plan.tasks[index] = local_task(clause, engine)
                continue
            if broad_reimbursement(clause) and not re.search("出差|差旅", query):
                task.topic = "报销咨询"
                task.need_clarification = True
            elif task.need_clarification and "窗口" in clause and "location" in requested_fields(clause):
                plan.tasks[index] = local_task(clause, engine)
                continue
        if task.need_clarification:
            task.matter_id = None
        elif task.matter_id:
            matches = engine.matches(" ".join([task.topic, *task.search_queries]))
            if not any(m["id"] == task.matter_id for m in matches):
                task.matter_id = None
        with_search_terms(task, engine)
    return plan
