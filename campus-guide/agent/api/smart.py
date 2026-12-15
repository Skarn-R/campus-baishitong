"""智能问答编排。两个协议共用同一次规划、生成及分项核验。"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Any

import config
from agent.api import common
from agent.api.ask_flow import CHITCHAT_ANSWER, INVALID_ANSWER, _state, problems_out, split_coordinated_query
from agent.api.models import AnswerSection, AskRequest, AskResponse, Citation, Confidence
from agent.api.smart_runtime import SmartRuntime, model_text
from agent.conversation import ambiguous_reference, resolve_context
from agent.evidence import TaskEvidence, allocate_evidence, retrieve_task
from agent.generate import SectionLineParser, cited_indices, smart_messages
from agent.llm_guard import CallMetrics, RetryNotice, remaining
from agent.query_planner import (
    BROAD_REIMBURSEMENT, QueryPlan, explicit_tasks, local_task, needs_planning, parse_plan, plan_messages,
)
from agent.stream_parser import SectionSentenceParser
from retrieval.cite import is_refusal, verify_section
from retrieval.hybrid import SearchHit

UNAVAILABLE = "AI 智能问答暂时不可用，请重试或手动切换到资料检索。"
NO_EVIDENCE = "这个我暂时没查到相关规定。"
PARTIAL_EVIDENCE = "其余信息暂未查到依据。"
MISSING_AMOUNT = "资料未明确具体金额。"
CONFLICT_NOTICE = "材料存在差异，请向主管部门核实。"
Event = tuple[str, Any]


def _section(task_id: str, group: TaskEvidence) -> AnswerSection:
    task = group.task
    section = AnswerSection(task_id=task_id, topic=task.topic, status="refused", answer=NO_EVIDENCE)
    if task.need_clarification:
        section.status = "clarify"
        if "报销" in task.topic:
            section.answer = BROAD_REIMBURSEMENT
            section.followups = ["差旅费报销需要哪些材料？", "其他费用报销"]
        else:
            section.answer = "请补充你想咨询的具体事项或办理环节。"
    elif group.missing_amount:
        section.answer = "现有资料未明确具体金额。"
    return section


def _verify(
    section: AnswerSection, text: str, evidence: dict[int, str], group: TaskEvidence, response: AskResponse,
) -> str:
    conflict = text.startswith("材料冲突")
    text = text.removeprefix("材料冲突").lstrip("：，。 ")
    accepted, problems = verify_section(text, evidence)
    response.problems.extend(problems_out(problems))
    appended = "".join(accepted)
    section.answer += appended
    section.citation_indices = list(dict.fromkeys(
        section.citation_indices + cited_indices(appended)
    ))
    if conflict and accepted:
        section.status = "conflict"
    elif section.status != "conflict" and section.citation_indices and (
        section.status == "partial" or problems or is_refusal(text) or group.missing_amount
    ):
        section.status = "partial"
    elif accepted and section.status != "conflict":
        section.status = "answered"
    if section.status == "conflict":
        section.matter_id = None
        section.guide_available = False
    elif accepted and group.task.matter_id:
        section.matter_id = group.task.matter_id
        section.guide_available = True
    return appended


def _finish(response: AskResponse, hits: list[SearchHit]) -> None:
    sections = response.sections
    used = {idx for part in sections for idx in part.citation_indices}
    response.citations = [
        _citation(i, hit)
        for i, hit in enumerate(hits, 1) if i in used
    ]
    response.answer = "\n\n".join(f"{part.topic}：{part.answer}" for part in sections)
    response.followups = [item for part in sections for item in part.followups]
    if response.result_status == "interrupted":
        response.confidence = Confidence(level="low", reason="生成中断或分段不完整，请重试")
    elif all(part.status == "answered" for part in sections):
        response.result_status = "answered"
        response.confidence = Confidence(level="high", reason="各事项均有通过校验的出处")
    elif used:
        response.result_status = "partial"
        response.confidence = Confidence(level="medium", reason="部分事项需要补充或核实")
    elif any(part.status == "clarify" for part in sections):
        response.result_status = "clarify"
        response.confidence = Confidence(level="low", reason="需要补充信息")
    else:
        response.result_status = "refused"


def _citation(index: int, hit: SearchHit) -> Citation:
    return Citation(idx=index, snippet=hit["text"], **hit)


def _complete_section(part: AnswerSection, group: TaskEvidence, incomplete_evidence: bool) -> None:
    if part.status == "conflict":
        part.answer = CONFLICT_NOTICE + part.answer
    elif part.citation_indices and (incomplete_evidence or group.missing_amount):
        part.status = "partial"
        part.answer += MISSING_AMOUNT if group.missing_amount else PARTIAL_EVIDENCE
    elif not part.answer:
        part.answer = NO_EVIDENCE


async def _section_text(
    req: AskRequest, state: dict[str, Any], hits: list[SearchHit], tasks: list[dict[str, object]],
    runtime: SmartRuntime, deadline: float, metrics: CallMetrics, on_retry: RetryNotice | None,
) -> AsyncGenerator[tuple[str, str], None]:
    ids = [str(task["id"]) for task in tasks]
    parser = SectionSentenceParser(ids) if req.stream_mode == "sentence" else SectionLineParser(ids)
    messages = smart_messages(state["generator"], req.query, hits, tasks)
    async with aclosing(model_text(
        state["llm"], runtime.pool, messages, config.llm_temperature(),
        stream=True, deadline=deadline, metrics=metrics, on_retry=on_retry,
    )) as pieces:
        async for piece in pieces:
            for item in parser.feed(piece):
                yield item
    for item in parser.feed("", final=True):
        yield item
    if isinstance(parser, SectionSentenceParser) and parser.incomplete:
        raise RuntimeError("模型输出的分项或句子不完整")


async def _generate(
    response: AskResponse, groups: list[TaskEvidence], hits: list[SearchHit],
    req: AskRequest, state: dict[str, Any], deadline: float, timings: dict[str, int], monotonic_started: float,
    runtime: SmartRuntime, metrics: CallMetrics, on_retry: RetryNotice | None,
) -> AsyncGenerator[Event, None]:
    live = getattr(state["service"], "live", None)
    if callable(live) and hits:
        valid = await runtime.run_local(deadline, live, [hit["chunk_id"] for hit in hits])
        hits = [hit for hit in hits if hit["chunk_id"] in valid]
        for group in groups:
            group.hits = [hit for hit in group.hits if hit["chunk_id"] in valid]
    positions = {hit["chunk_id"]: i for i, hit in enumerate(hits, 1)}
    scopes: dict[str, tuple[AnswerSection, TaskEvidence, dict[int, str]]] = {}
    tasks: list[dict[str, object]] = []
    for index, group in enumerate(groups, 1):
        task_id = f"t{index}"
        section = _section(task_id, group)
        if group.hits:
            section.answer = ""
        response.sections.append(section)
        if group.hits:
            scope = {positions[h["chunk_id"]]: h["text"][:800] for h in group.hits}
            scopes[task_id] = (section, group, scope)
            tasks.append({"id": task_id, "topic": section.topic, "allowed": list(scope),
                          "queries": group.task.search_queries, "fields": group.task.requested_fields})
    enhanced = req.stream and req.stream_mode == "sentence"
    sequence = 0
    if enhanced:
        yield "tasks", {"tasks": [{"task_id": part.task_id, "topic": part.topic} for part in response.sections]}
        for part in response.sections:
            if part.task_id not in scopes:
                yield "section_done", part.model_dump()
    if not tasks:
        _finish(response, hits)
        return
    yield "progress", {"stage": "generation", "message": "正在整理分项回答"}
    response.model_calls += 1
    seen: set[str] = set()
    generation_started = time.monotonic()
    first_verified_at: float | None = None
    incomplete_evidence: set[str] = set()
    completed: set[str] = set()
    active: str | None = None
    try:
        async with aclosing(_section_text(req, state, hits, tasks, runtime, deadline, metrics, on_retry)) as sections:
            async for task_id, text in sections:
                remaining(deadline)
                if task_id not in scopes:
                    response.result_status = "interrupted"
                    continue
                if enhanced and active is not None and active != task_id and active not in completed:
                    previous, previous_group, _ = scopes[active]
                    _complete_section(previous, previous_group, active in incomplete_evidence)
                    completed.add(active)
                    yield "section_done", previous.model_dump()
                active = task_id
                seen.add(task_id)
                part, group, scope = scopes[task_id]
                verification_started = time.monotonic()
                problem_count = len(response.problems)
                references = [i for i in cited_indices(text) if i in scope]
                if callable(live) and references:
                    valid = await runtime.run_local(deadline, live, [hits[i - 1]["chunk_id"] for i in references])
                    scope = {index: source for index, source in scope.items()
                             if index not in references or hits[index - 1]["chunk_id"] in valid}
                verified_text = _verify(part, text, scope, group, response)
                if len(response.problems) > problem_count or is_refusal(text):
                    incomplete_evidence.add(task_id)
                timings["verification_ms"] = timings.get("verification_ms", 0) + round(
                    (time.monotonic() - verification_started) * 1000
                )
                if verified_text:
                    if first_verified_at is None:
                        first_verified_at = time.monotonic()
                        timings["first_verified_ms"] = round((first_verified_at - monotonic_started) * 1000)
                    delta = {"task_id": task_id, "text": verified_text}
                    sequence += 1
                    if enhanced:
                        delta.update(seq=sequence, citations=[
                            _citation(i, hits[i - 1]).model_dump() for i in cited_indices(verified_text)
                        ])
                    yield "delta", delta
    except (RuntimeError, TimeoutError) as exc:
        if not seen and not enhanced:
            raise
        if not seen:
            response.answer = UNAVAILABLE
            response.result_status = "unavailable"
            response.sections.clear()
            return
        common.log_event(logging.WARNING, "smart_interrupted", error=type(exc).__name__)
        response.result_status = "interrupted"
    yield "progress", {"stage": "verification", "message": "正在汇总已核验的出处"}
    timings["generation_ms"] = round((time.monotonic() - generation_started) * 1000)
    for task_id, (part, group, _) in scopes.items():
        if task_id in completed:
            continue
        if task_id not in seen:
            part.status = "interrupted"
            part.answer = "未收到完整的分项回答，请重试。"
            response.result_status = "interrupted"
        else:
            _complete_section(part, group, task_id in incomplete_evidence)
        if enhanced:
            yield "section_done", part.model_dump()
    response.generation_source = "llm" if seen else "none"
    used = {i for part in response.sections for i in part.citation_indices}
    if callable(live) and used:
        ids = [hits[i - 1]["chunk_id"] for i in used]
        # 已传输的事件无法撤回。最终响应移除在问答期间失效的分项。
        valid = await runtime.run_local(deadline, live, ids) if deadline > time.monotonic() else set()
        for part in response.sections:
            if any(hits[i - 1]["chunk_id"] not in valid for i in part.citation_indices):
                part.answer = "资料在回答期间发生变更，请重新查询。"
                part.status = "interrupted"
                part.citation_indices.clear()
                part.matter_id = None
                part.guide_available = False
                response.result_status = "interrupted"
    _finish(response, hits)


async def _execute(
    req: AskRequest, response: AskResponse, state: dict[str, Any], deadline: float,
    timings: dict[str, int], monotonic_started: float, runtime: SmartRuntime,
    metrics: CallMetrics, on_retry: RetryNotice | None,
) -> AsyncGenerator[Event, None]:
    query = req.query
    if response.route in ("invalid", "chitchat"):
        response.answer = INVALID_ANSWER if response.route == "invalid" else CHITCHAT_ANSWER
        response.result_status = "refused" if response.route == "invalid" else "answered"
        response.confidence = Confidence(level="low", reason="系统提示")
        return
    if not state.get("llm"):
        response.result_status = "unavailable"
        response.answer = UNAVAILABLE
        return
    if not any(chunk.get("status", "有效") == "有效" for chunk in state["chunks"]):
        response.answer = "当前知识库暂无资料。"
        return
    yield "progress", {"stage": "planning", "message": "正在理解问题"}
    engine = common.sop_engine()
    context = resolve_context(query, req.context.model_dump() if req.context else {}, engine)
    if ambiguous_reference(query, context):
        response.result_status = "clarify"
        response.answer = f"你问的是{context['active_topic']}中的哪一项？"
        topics = context["active_topic"].split("、")[:config.smart_max_tasks()]
        response.followups = [f"{topic}，{query}"[:500] for topic in topics]
        return
    response.planner_source = "rule"
    groups: list[TaskEvidence] = []
    retrieval_started = time.monotonic()
    if not needs_planning(query, engine) and not context:
        yield "progress", {"stage": "retrieval", "message": "正在检索校园资料"}
        first = await runtime.run_local(deadline, retrieve_task, local_task(query, engine), state["service"])
        timings["retrieval_ms"] = round((time.monotonic() - retrieval_started) * 1000)
        if first.hits or first.task.need_clarification or first.missing_amount:
            groups.append(first)
    if not groups and not context:
        tasks = explicit_tasks(query, engine)
        if len(tasks) > config.smart_max_tasks():
            response.result_status = "clarify"
            response.answer = f"每次最多处理 {config.smart_max_tasks()} 个事项，请分批提问。"
            return
        if tasks:
            yield "progress", {"stage": "retrieval", "message": "正在分别检索各事项的校园资料"}
            candidates = []
            for task in tasks:
                group = await runtime.run_local(deadline, retrieve_task, task, state["service"])
                candidates.append(group)
            timings["retrieval_ms"] = round((time.monotonic() - retrieval_started) * 1000)
            if all(group.hits or group.task.need_clarification or group.missing_amount for group in candidates):
                groups = candidates
    if not groups:
        planning_started = time.monotonic()
        response.model_calls += 1
        try:
            planner_deadline = min(deadline, time.monotonic() + config.planner_timeout())
            raw = "".join([piece async for piece in model_text(
                state["llm"], runtime.pool, plan_messages(query, engine, context), 0.0,
                stream=False, deadline=planner_deadline, metrics=metrics, on_retry=on_retry,
            )])
            plan = parse_plan(raw, query, engine, context)
            timings["planning_ms"] = round((time.monotonic() - planning_started) * 1000)
            response.planner_source = "llm"
        except ValueError:
            common.log_event(logging.WARNING, "invalid_smart_plan")
            split = split_coordinated_query(query)
            if len(split) < 2 or len(engine.matches(query)) > len(split):
                response.result_status = "clarify"
                response.answer = "暂时无法确定各项需求，请分别说明想办理的事项。"
                return
            plan = QueryPlan(tasks=[local_task(item, engine) for item in split])
        if plan.overflow or len(plan.tasks) > config.smart_max_tasks():
            response.result_status = "clarify"
            response.answer = f"每次最多处理 {config.smart_max_tasks()} 个事项，请分批提问。"
            return
        for index, task in enumerate(plan.tasks):
            remaining(deadline)
            yield "progress", {"stage": "retrieval", "task_count": len(plan.tasks), "completed": index,
                               "message": f"已识别 {len(plan.tasks)} 个事项，正在核对第 {index + 1} 项资料"}
            one_retrieval_started = time.monotonic()
            groups.append(await runtime.run_local(deadline, retrieve_task, task, state["service"]))
            timings["retrieval_ms"] = timings.get("retrieval_ms", 0) + round(
                (time.monotonic() - one_retrieval_started) * 1000
            )
    hits = allocate_evidence(groups)
    async with aclosing(_generate(
        response, groups, hits, req, state, deadline, timings, monotonic_started, runtime, metrics, on_retry,
    )) as events:
        async for event in events:
            yield event


async def run_smart(
    req: AskRequest, msg_id: str, runtime: SmartRuntime, on_retry: RetryNotice | None = None,
) -> AsyncGenerator[Event, None]:
    started = time.time()
    monotonic_started = time.monotonic()
    timings: dict[str, int] = {}
    deadline = time.monotonic() + config.ask_total_timeout()
    state = (await runtime.run_local(deadline, _state)).copy()
    route = state["router"].route(req.query)["route"]
    response = AskResponse(msg_id=msg_id, route=route, profile="smart", result_status="refused", latency_ms=0,
                           answer=NO_EVIDENCE, confidence=Confidence(level="low", reason="材料支撑不足"))
    metrics = CallMetrics()
    yield "meta", {"msg_id": msg_id, "route": route}
    try:
        async with aclosing(_execute(
            req, response, state, deadline, timings, monotonic_started, runtime, metrics, on_retry,
        )) as events:
            async for event in events:
                yield event
    except asyncio.CancelledError:
        common.log_event(logging.INFO, "smart_cancelled", calls=response.model_calls, attempts=metrics.attempts)
        raise
    except (RuntimeError, TimeoutError) as exc:
        common.log_event(logging.WARNING, "smart_unavailable", error=type(exc).__name__)
        response.sections.clear()
        response.answer = UNAVAILABLE
        response.result_status = "unavailable"
    if response.result_status == "unavailable":
        response.confidence = Confidence(level="low", reason="模型服务不可用")
    response.latency_ms = common.record_latency(started)
    timings["total_ms"] = round((time.monotonic() - monotonic_started) * 1000)
    response.timings_ms = timings
    if req.stream_mode == "sentence" or not req.stream:
        response.model_attempts = metrics.attempts
    common.log_event(logging.INFO, "smart_completed", status=response.result_status, calls=response.model_calls,
                     attempts=metrics.attempts, planner=response.planner_source, tasks=len(response.sections),
                     latency_ms=response.latency_ms)
    yield "final", response
