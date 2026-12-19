# -*- coding: utf-8 -*-
"""工具调用式问答引擎：模型自主检索，逐句核验后推送。

引擎只产出事件，不发送 meta；meta、取消与 HTTP 映射由路由层负责。
日志只记录状态、次数和耗时，不记录问题原文。
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import config
from agent.llm import ChatMessage, ToolCall, ToolsUnsupported
from agent.llm_guard import CallMetrics, RetryNotice
from agent.qa.evidence import EvidenceBook
from agent.qa.guard import BLOCKED_ANSWER, blocked
from agent.qa.history import clarify_streak, normalize, wants_direct
from agent.qa.refs import REF_VARIANT, normalize_refs
from agent.qa.stream import SentenceStream
from agent.qa.tools import ToolRunner, tool_schemas
from retrieval.cite import check_sentence, is_refusal

if TYPE_CHECKING:  # 仅用于类型注解；运行时导入 agent.api 会触发整包路由加载，造成循环导入
    from agent.api.smart_runtime import SmartRuntime

logger = logging.getLogger(__name__)

UNAVAILABLE_ANSWER = "AI 智能问答暂时不可用，请重试或切换到资料检索。"
FORCE_NOTICE = "请基于已检索资料直接作答，资料不足的部分说明未查到。"
NO_ASK_NOTICE = "本轮不要追问，直接基于资料作答。"
GUIDE_MAX_CALLS = 2
GUIDE_QUERY_CHARS = 100
PROMPTS = Path(__file__).resolve().parents[2] / "prompts"

Event = tuple[str, Any]


@dataclass
class GuideSpec:
    matter_id: str
    name: str
    goal: str
    keywords: list[str] = field(default_factory=list)
    conditions: dict[str, str] = field(default_factory=dict)


@dataclass
class QAInput:
    query: str
    history: list = field(default_factory=list)
    guide: GuideSpec | None = None


@dataclass
class QAResult:
    msg_id: str
    route: str = "qa"  # qa | invalid
    answer: str = ""
    citations: list[dict] = field(default_factory=list)
    result_status: str = "answered"  # answered|partial|clarify|refused|unavailable|interrupted
    confidence: dict = field(default_factory=lambda: {"level": "low", "score": 0.0, "reason": ""})
    clarification: dict | None = None
    followups: list[str] = field(default_factory=list)
    guide: dict | None = None
    problems: list[dict] = field(default_factory=list)
    model_calls: int = 0
    model_attempts: int = 0
    tool_trace: list[dict] = field(default_factory=list)
    timings_ms: dict[str, int] = field(default_factory=dict)
    latency_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _read_prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8").strip()


def _confidence(level: str, reason: str) -> dict:
    return {"level": level, "score": {"high": 0.9, "medium": 0.6, "low": 0.3}[level], "reason": reason}


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


@dataclass
class _Sentence:
    text: str
    verified: bool
    reason: str | None
    refs: list[int]


class _Turn:
    """单轮运行状态：把句子推送、核验与统计集中在一处，便于主循环保持清晰。"""

    def __init__(self, msg_id: str, started: float) -> None:
        self.msg_id = msg_id
        self.started = started
        self.book = EvidenceBook(config.qa_max_evidence())
        self.stream = SentenceStream()
        self.sentences: list[_Sentence] = []
        self.seq = 0
        self.model_calls = 0
        self.metrics = CallMetrics()
        self.trace: list[dict] = []
        self.timings: dict[str, int] = {"retrieval_ms": 0}
        self.clarification: dict | None = None

    def deltas(self, pieces: list[str]) -> list[Event]:
        events: list[Event] = []
        for piece in pieces:
            body = piece.strip()
            if not body:
                continue
            check = check_sentence(body, self.book.sources())
            lead = piece[:len(piece) - len(piece.lstrip())]
            trail = piece[len(piece.rstrip()):]
            text = lead + check.text + trail
            self.sentences.append(_Sentence(text, check.verified, check.reason, check.refs))
            self.seq += 1
            self.timings.setdefault("first_delta_ms", _ms(self.started))
            events.append(("delta", {
                "seq": self.seq, "text": text, "verified": check.verified,
                "note": None if check.verified else check.reason,
                "citations": self.book.citations(check.refs),
            }))
        return events

    @property
    def answer(self) -> str:
        return "".join(s.text for s in self.sentences).strip()

    @property
    def used(self) -> list[int]:
        return sorted({n for s in self.sentences for n in s.refs})


def _tool_call_message(calls: list[ToolCall]) -> ChatMessage:
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
        for c in calls
    ]}


def _query_of(call: ToolCall) -> str:
    try:
        value = json.loads(call.arguments or "{}").get("query", "")
        return value if isinstance(value, str) else ""
    except (ValueError, AttributeError):
        return ""


def _progress(stage: str, message: str) -> Event:
    return "progress", {"stage": stage, "message": message}


async def _model_events(
    llm: Any, runtime: "SmartRuntime", messages: list[ChatMessage], tools: list[dict] | None, *,
    deadline: float, metrics: CallMetrics, on_retry: RetryNotice | None,
) -> AsyncGenerator[tuple[str, Any], None]:
    """统一为 ("text", str) / ("tool_calls", list[ToolCall])；不支持工具的客户端只产出正文。"""
    if getattr(llm, "supports_tools", False) and hasattr(llm, "chat_tools_async"):
        async with aclosing(llm.chat_tools_async(
            runtime.pool, messages, tools, "auto" if tools else None,
            temperature=config.llm_temperature(), deadline=deadline, metrics=metrics, on_retry=on_retry,
        )) as events:
            async for event in events:
                yield event
        return
    from agent.api.smart_runtime import model_text  # 延迟导入，避免与 API 包循环依赖

    async with aclosing(model_text(
        llm, runtime.pool, messages, config.llm_temperature(),
        stream=True, deadline=deadline, metrics=metrics, on_retry=on_retry,
    )) as pieces:
        async for piece in pieces:
            yield "text", piece


async def _load_state(runtime: "SmartRuntime", deadline: float, state: dict | None) -> dict:
    if state is not None:
        return state
    from agent.api.common import _state  # 延迟导入，避免与 API 包循环依赖

    return (await runtime.run_local(deadline, _state)).copy()


async def _load_catalog(runtime: "SmartRuntime", deadline: float, sop: Any) -> dict[str, str]:
    try:
        if sop is None:
            from agent.api import common

            sop = await runtime.run_local(deadline, common.sop_engine)
        return {str(m["id"]): str(m.get("name", "")) for m in sop.list_matters()}
    except Exception as exc:  # noqa: BLE001 目录不可用时按空目录处理，不影响作答
        logger.warning("qa catalog unavailable: %s", type(exc).__name__)
        return {}


async def _pre_search(runtime: "SmartRuntime", runner: ToolRunner, turn: _Turn, deadline: float,
                      queries: list[str]) -> str:
    """预检索：经 ToolRunner 执行并汇总文本，供不能使用 tool 角色的场景追加为 user 消息。"""
    parts: list[str] = []
    for query in queries:
        started = time.monotonic()
        try:
            result = await runtime.run_local(
                deadline, runner.run, "search_policy",
                json.dumps({"query": query[:GUIDE_QUERY_CHARS], "top_k": 8}, ensure_ascii=False))
        finally:
            turn.timings["retrieval_ms"] += _ms(started)
        turn.trace.append(result.trace)
        parts.append(result.content)
    return "资料：\n" + "\n\n".join(parts)


async def _run(inp: QAInput, runtime: "SmartRuntime", turn: _Turn, state: dict | None, sop: Any,
               on_retry: RetryNotice | None, out: dict) -> AsyncGenerator[Event, None]:
    """主循环。out 回传状态判定所需的失败标记。"""
    guide = inp.guide
    deadline = turn.started + (config.ask_total_timeout() if guide else config.qa_total_timeout())
    try:
        state = await _load_state(runtime, deadline, state)
    except Exception as exc:  # noqa: BLE001
        logger.warning("qa state unavailable: %s", type(exc).__name__)
        out["failed"] = True
        return
    llm = state.get("llm")
    if llm is None:
        out["failed"] = True
        return

    service = state["service"]
    catalog = await _load_catalog(runtime, deadline, sop)
    out["state"], out["catalog"] = state, catalog
    runner = ToolRunner(service, turn.book, max_calls=6)
    max_calls = min(GUIDE_MAX_CALLS, config.qa_max_model_calls()) if guide else config.qa_max_model_calls()

    system = _read_prompt("qa_system.txt")
    allow_ask = not guide and clarify_streak(inp.history) < 2 and not wants_direct(inp.query)
    if guide:
        system += "\n\n" + _read_prompt("guide_generation.txt")
        system += "\n办理条件（数据）：" + json.dumps(guide.conditions, ensure_ascii=False)
        system += "\n本轮资料已在用户消息中提供，不要追问，也不要输出【向导】尾注。"
    else:
        system += "\n\n事项目录（JSON，id 到名称）：" + json.dumps(catalog, ensure_ascii=False)
        if not allow_ask:
            system += "\n" + NO_ASK_NOTICE
    messages: list[ChatMessage] = [{"role": "system", "content": system}]
    messages += normalize(inp.history, max_turns=config.context_turns(), max_chars=config.context_chars())
    messages.append({"role": "user", "content": inp.query})

    tools_ok = bool(getattr(llm, "supports_tools", False))
    if guide:
        pre = [f"{guide.name} {guide.goal}".strip(), *guide.keywords[:2]]
        yield _progress("searching", f"正在检索：{guide.name}")
        messages.append({"role": "user", "content": await _pre_search(runtime, runner, turn, deadline, pre)})
        schemas = tool_schemas(allow_search=False, allow_read=True, allow_ask=False)
    elif not tools_ok:
        yield _progress("searching", f"正在检索：{inp.query[:30]}")
        messages.append({"role": "user", "content": await _pre_search(runtime, runner, turn, deadline, [inp.query])})
        schemas = None
    else:
        schemas = tool_schemas(allow_search=True, allow_read=True, allow_ask=allow_ask)
    if schemas is not None and not tools_ok:
        schemas = None
    yield _progress("thinking", "正在理解你的问题")

    while turn.model_calls < max_calls:
        now = time.monotonic()
        if now >= deadline:
            out["failed"] = True
            return
        force = (schemas is None or turn.model_calls + 1 >= max_calls
                 or deadline - now < config.qa_force_answer_seconds() or runner.calls >= runner.max_calls)
        tools = None if force else schemas
        call_messages = messages + [{"role": "system", "content": FORCE_NOTICE}] if tools is None else messages
        turn.model_calls += 1

        streaming = tools is None
        buf = ""
        calls: list[ToolCall] = []
        if streaming:
            yield _progress("answering", "正在整理答案")
        try:
            async with aclosing(_model_events(
                llm, runtime, call_messages, tools, deadline=deadline, metrics=turn.metrics, on_retry=on_retry,
            )) as events:
                async for kind, value in events:
                    if kind == "tool_calls":
                        if streaming:
                            logger.warning("qa tool_calls ignored after answer started")
                        else:
                            calls = list(value)
                        continue
                    if streaming:
                        for event in turn.deltas(turn.stream.feed(value)):
                            yield event
                        continue
                    buf += value
                    # 只有本轮已检索到证据且出现引用编号，才能判定这是最终答案并提前推送；
                    # 否则缓冲到本次调用结束，再按有无 tool_calls 决定丢弃前导语还是作为答案。
                    if REF_VARIANT.search(normalize_refs(buf)) and turn.book.sources():
                        streaming = True
                        yield _progress("answering", "正在整理答案")
                        for event in turn.deltas(turn.stream.feed(buf)):
                            yield event
                        buf = ""
        except ToolsUnsupported:
            if schemas is None:
                out["failed"] = True
                return
            logger.warning("qa tools unsupported, falling back to pre-search")
            schemas = None
            if not guide:
                yield _progress("searching", f"正在检索：{inp.query[:30]}")
                messages.append({"role": "user", "content":
                                 await _pre_search(runtime, runner, turn, deadline, [inp.query])})
            continue
        except Exception as exc:  # noqa: BLE001 模型失败、超时均走状态判定；取消异常不在此捕获
            logger.warning("qa model failed: %s", type(exc).__name__)
            out["failed"] = True
            return

        if streaming:
            return  # 已进入作答，本轮结束
        if not calls:
            # 没有工具调用：缓冲的正文就是答案（闲聊或很短的回答）
            for event in turn.deltas(turn.stream.feed(buf)):
                yield event
            return
        # 带工具调用：前导语丢弃
        messages.append(_tool_call_message(calls))
        for call in calls:
            if call.name == "search_policy":
                yield _progress("searching", f"正在检索：{_query_of(call)}")
            elif call.name == "read_document":
                yield _progress("reading", "正在展开资料上下文")
            started = time.monotonic()
            try:
                result = await runtime.run_local(deadline, runner.run, call.name, call.arguments)
            except Exception as exc:  # noqa: BLE001
                logger.warning("qa tool failed: %s", type(exc).__name__)
                out["failed"] = True
                return
            finally:
                turn.timings["retrieval_ms"] += _ms(started)
            turn.trace.append(result.trace)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result.content})
            if result.clarification:
                turn.clarification = result.clarification
                yield "clarification", result.clarification
                return


async def run_qa(
    inp: QAInput, runtime: "SmartRuntime", *, msg_id: str, on_retry: RetryNotice | None = None,
    state: dict | None = None, sop: Any = None,
) -> AsyncGenerator[tuple[str, Any], None]:
    """运行一轮问答，产出 progress / delta / clarification / final 事件。

    state、sop 可注入以便测试；缺省时取全局状态与已发布事项目录。
    """
    started = time.monotonic()
    turn = _Turn(msg_id, started)

    def finish(result: QAResult) -> Event:
        result.model_calls = turn.model_calls
        result.model_attempts = turn.metrics.attempts
        result.tool_trace = turn.trace
        turn.timings["total_ms"] = _ms(started)
        result.timings_ms = dict(turn.timings)
        result.latency_ms = turn.timings["total_ms"]
        logger.info("qa done status=%s calls=%d attempts=%d ms=%d", result.result_status,
                    result.model_calls, result.model_attempts, result.latency_ms)
        return "final", result

    if blocked(inp.query):
        yield finish(QAResult(msg_id, route="invalid", answer=BLOCKED_ANSWER, result_status="refused",
                              confidence=_confidence("low", "请求被安全规则拦截")))
        return

    out: dict[str, Any] = {}
    try:
        async for event in _run(inp, runtime, turn, state, sop, on_retry, out):
            yield event
    except Exception as exc:  # noqa: BLE001 超时等异常按失败处理；CancelledError 是 BaseException，不在此捕获
        logger.warning("qa run failed: %s", type(exc).__name__)
        out["failed"] = True
    failed = bool(out.get("failed"))
    if not failed:
        try:
            flushed = turn.deltas(turn.stream.flush())
        except Exception as exc:  # noqa: BLE001
            logger.warning("qa flush failed: %s", type(exc).__name__)
            flushed, failed = [], True
        for event in flushed:
            yield event

    result = QAResult(msg_id, followups=list(turn.stream.followups))
    deadline = started + (config.ask_total_timeout() if inp.guide else config.qa_total_timeout())
    sentences = turn.sentences
    used = turn.used
    result.answer = turn.answer
    result.citations = turn.book.citations(used)
    result.problems = [{"sentence": s.text.strip(), "reason": s.reason or "未核验"}
                       for s in sentences if not s.verified]

    if turn.clarification:
        c = turn.clarification
        result.result_status = "clarify"
        result.answer = c["question"]
        result.citations = []
        result.clarification = c
        result.followups = list(c.get("options", []))
        result.confidence = _confidence("medium", "需要进一步确认条件")
        yield finish(result)
        return

    if failed:
        if not sentences:
            result.result_status = "unavailable"
            result.answer = UNAVAILABLE_ANSWER
            result.confidence = _confidence("low", "模型暂不可用")
        else:
            result.result_status = "interrupted"
            result.confidence = _confidence("low", "回答被中断，仅保留已核验输出的部分")
        yield finish(result)
        return

    if not sentences:
        result.result_status = "unavailable"
        result.answer = UNAVAILABLE_ANSWER
        result.confidence = _confidence("low", "模型没有返回内容")
        yield finish(result)
        return

    # 引导事项：必须在已发布目录中
    guide_id = turn.stream.guide_id
    if guide_id and not inp.guide:
        catalog = out.get("catalog", {})
        if guide_id in catalog:
            result.guide = {"matter_id": guide_id, "name": catalog[guide_id]}

    stale: set[int] = set()
    review_note = ""
    loaded = out.get("state")
    live = getattr(loaded["service"], "live", None) if loaded else None
    if callable(live) and used:
        if deadline - time.monotonic() < 1:
            review_note = "未完成出处复核"
        else:
            try:
                ids = [turn.book.get(n)["chunk_id"] for n in used]
                valid = await runtime.run_local(deadline, live, ids)
                stale = {n for n in used if turn.book.get(n)["chunk_id"] not in valid}
            except Exception as exc:  # noqa: BLE001
                logger.warning("qa live check failed: %s", type(exc).__name__)
                review_note = "未完成出处复核"
    for s in sentences:
        if stale.intersection(s.refs):
            result.problems.append({"sentence": s.text.strip(), "reason": "资料已变更"})

    if used:
        if result.problems:
            result.result_status = "partial"
            result.confidence = _confidence("medium", "部分句子未通过核验，请核对原文")
        else:
            result.result_status = "answered"
            result.confidence = _confidence("high", review_note or "所有句子均有出处并通过核验")
    elif is_refusal(result.answer):
        result.result_status = "refused"
        result.confidence = _confidence("low", "未找到相关资料")
    else:
        result.result_status = "answered"
        result.confidence = _confidence("low", "未引用资料")
        if result.problems:
            result.result_status = "partial"
    yield finish(result)

