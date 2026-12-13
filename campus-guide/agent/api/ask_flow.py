# -*- coding: utf-8 -*-
"""问答编排：路由 → 检索（含多子问题拆分）→ 生成 → 引用校验 → 置信度。

本模块只做纯函数与流程编排，不注册路由；`ask.py` 与流式接口共用这里的结果。
"""
from __future__ import annotations

import logging
import re
import time
from typing import Any, Literal

import config
from agent.api import common
from agent.api.models import Citation, CitationProblemOut, Confidence
from agent.generate import cited_indices
from retrieval.cite import CitationProblem, is_refusal, verified_indices
from retrieval.text import split_sentences

INVALID_ANSWER = "这个我不能帮你处理，请换一个校园事务相关的问题。"
CHITCHAT_ANSWER = "你好，我是校园百事通，可以问我报销、校园卡、缓考等校园事务。"
REFUSE_ANSWER = "这个我暂时没查到相关规定。建议直接咨询相关部门，或换一个说法再问一次。"
CLARIFY_ANSWER = "这个我暂时没查到相关规定。你指的是下面哪份材料里的具体规定？"
"""四种固定话术；评测脚本的拒答判定依赖 REFUSE_ANSWER 中的“没查到相关规定”。"""

RETRIEVAL_MODES = {
    "vector_only": "vector_only",
    "bm25_only": "bm25_only",
    "no_rrf": "no_rrf",
    "no_rerank": "no_rerank",
}
"""消融模式到检索模式的映射；no_cite / no_retrieval 不走这里。"""

_COORDINATED_SUBJECT_RE = re.compile(
    r"^(?P<left>[^，,。！？?]{1,24}?)(?:和|与)(?P<right>[^，,。！？?]{1,24}?)"
    r"(?P<predicate>超过[^，,。！？?]{1,36}?)(?:，|,)?分别(?P<tail>[^？?。]*)[？?。]*$"
)
_COORDINATED_QUESTION_RE = re.compile(
    r"^(?P<left>[^，,。！？?]{1,32}?)(?:和|与)(?P<right>[^，,。！？?]{1,32}?)"
    r"分别(?P<tail>[^？?。]*)[？?。]*$"
)


def split_coordinated_query(query: str) -> list[str]:
    """仅拆分结构明确的“A和B分别……”问题，不依赖模型改写。"""
    text = query.strip()
    match = _COORDINATED_SUBJECT_RE.match(text)
    if match:
        parts = match.groupdict()
        predicate = parts["predicate"]
        if "超过一定天数" in predicate:
            predicate = "超过多少天需要谁审批"
            return [f"{parts['left']}{predicate}？", f"{parts['right']}{predicate}？"]
        if predicate.startswith("超过"):
            predicate = "超过" + predicate[2:]
        tail = parts["tail"].strip()
        if tail and not tail.startswith("分别"):
            tail = f"，分别{tail}"
        suffix = f"{predicate}{tail}？".strip()
        return [f"{parts['left']}{suffix}", f"{parts['right']}{suffix}"]
    match = _COORDINATED_QUESTION_RE.match(text)
    if match:
        parts = match.groupdict()
        tail = parts["tail"].strip()
        if re.match(r"^(?:在哪里|在何处|何时|什么时候|多久|多少|什么|如何|怎么|是否|需不需要|要不要)", tail):
            suffix = f"分别{tail}？"
        else:
            suffix = f"{tail}？"
        return [f"{parts['left']}{suffix}", f"{parts['right']}{suffix}"]
    return [text]


def balanced_hits(groups: list[list[Any]], limit: int) -> list[Any]:
    """逐轮从每组取一个未使用的块，空组剩余名额由其他组使用。"""
    selected: dict[str, Any] = {}
    queues = [iter(group) for group in groups]
    while len(selected) < limit:
        before = len(selected)
        for queue in queues:
            for hit in queue:
                if hit["chunk_id"] not in selected:
                    selected[hit["chunk_id"]] = hit
                    break
            if len(selected) == limit:
                break
        if len(selected) == before:
            break
    return list(selected.values())


def build_citations(
    hits: list[Any], answer: str, problems: list[CitationProblem], ablation: str | None = None,
) -> list[Citation]:
    """只返回实际引用、每处均有支撑的块；编号沿用模型所见的材料序号。"""
    if ablation in {"no_cite", "no_retrieval"}:
        return []
    evidence = {i: hit["text"] for i, hit in enumerate(hits, 1)}
    verified = verified_indices(answer, evidence, problems)
    return [
        Citation(
            idx=index,
            chunk_id=hit["chunk_id"],
            doc_id=hit.get("doc_id", ""),
            doc_title=hit["doc_title"],
            section_path=hit["section_path"],
            page=hit["page"],
            snippet=hit["text"],
            source_url=hit["source_url"],
        )
        for index, hit in enumerate(hits, 1)
        if index in verified
    ]


def _state() -> dict[str, Any]:
    """在调用时解析运行时状态。

    经过 `agent.api` 包属性查找，使测试可以 monkeypatch `agent.api.get_state`
    替换整条依赖链（路由、检索、生成器），无需改动内部实现。
    """
    from agent.api import get_state as _package_get_state

    return _package_get_state()


def plan_ask(
    query: str,
    ablation: str | None = None,
) -> tuple[str, list[Any], tuple[str, Confidence] | None, dict[str, Any]]:
    """路由并检索；不需要生成时直接给出答案。

    Args:
        query: 用户问题。
        ablation: 评测用消融模式。

    Returns:
        (路由名, 命中的知识块, 提前给出的 (答案, 置信度), 结构化附加字段)。
        结构化附加字段含 matter/steps/checklist/followups，需要生成时 early 为 None。
    """
    state = _state()
    route_name = state["router"].route(query)["route"]
    extras: dict[str, Any] = {}
    if route_name == "invalid":
        return route_name, [], (INVALID_ANSWER, Confidence(level="low", reason="问题不在允许范围内")), extras
    if route_name == "chitchat":
        return route_name, [], (CHITCHAT_ANSWER, Confidence(level="medium", reason="问候或闲聊")), extras
    subqueries = split_coordinated_query(query)
    # 并列问题不能附上单个事项的全部步骤与清单。
    if route_name == "procedure" and len(subqueries) == 1:
        matter = common.find_matter(query)
        if matter:
            extras["matter"] = {"id": matter["id"], "name": matter["name"], "office": matter["office"]}
            extras["steps"] = matter["steps"]
            extras["checklist"] = [
                {"item": m["item"], "where": m["where"], "done": False}
                for m in matter["materials"]
            ]
    if ablation == "no_retrieval":
        # 无检索直答对照组：不查知识库，直接让模型凭通用知识回答
        return route_name, [], None, extras
    retrieval_started = time.perf_counter()
    threshold = config.refuse_score()
    if len(subqueries) > 1:
        per_query = max(2, config.top_k())
        groups = []
        for subquery in subqueries:
            matches = state["service"].search(
                subquery, top_k=per_query, mode=RETRIEVAL_MODES.get(ablation or ""),
            )
            groups.append([h for h in matches if h["score"] >= threshold])
        hits = balanced_hits(groups, max(per_query, 2 * len(subqueries)))
        retained = {h["chunk_id"] for h in hits}
        extras["subquery_sources"] = [
            {"query": question, "chunk_ids": [h["chunk_id"] for h in group if h["chunk_id"] in retained]}
            for question, group in zip(subqueries, groups)
        ]
        extras["subqueries"] = subqueries
    else:
        hits = state["service"].search(
            query,
            top_k=config.top_k(),
            mode=RETRIEVAL_MODES.get(ablation or ""),
        )
    top_score = max((h["score"] for h in hits), default=0.0)
    retrieval_ms = int((time.perf_counter() - retrieval_started) * 1000)
    extras["retrieval_ms"] = retrieval_ms
    common.log_event(
        logging.INFO,
        "ask_retrieval_timing",
        route=route_name,
        ablation=ablation,
        subqueries=len(subqueries),
        hits=len(hits),
        latency_ms=retrieval_ms,
    )
    missing_subqueries = [
        item["query"] for item in extras.get("subquery_sources", []) if not item["chunk_ids"]
    ]
    if len(subqueries) > 1 and hits and missing_subqueries:
        extras["missing_subqueries"] = missing_subqueries
        extras["followups"] = [f"关于“{subquery}”的具体规定，你要问的是哪一方面？" for subquery in missing_subqueries]
        common.log_event(
            logging.INFO,
            "ask_partial_multi_retrieval",
            missing_count=len(missing_subqueries),
            hits=len(hits),
            latency_ms=retrieval_ms,
        )
        return route_name, hits, None, extras
    if not hits or top_score < config.refuse_score():
        common.log_event(
            logging.WARNING,
            "retrieval_insufficient",
            route=route_name,
            ablation=ablation,
            hits=len(hits),
            top_score=round(float(top_score), 4),
        )
        if hits:
            # 有弱命中但不足：给澄清追问而不是死路拒答
            titles = []
            for h in hits:
                t = h.get("doc_title") or h.get("section_path")
                if t and t not in titles:
                    titles.append(t)
            extras["followups"] = [f"你是想问《{t}》里的具体规定吗？" for t in titles[:3]]
            return (
                route_name,
                [],
                (CLARIFY_ANSWER, Confidence(level="low", reason="命中分数不足，建议换个说法")),
                extras,
            )
        return route_name, [], (REFUSE_ANSWER, Confidence(level="low", reason="知识库中没有足够依据")), extras
    return route_name, hits, None, extras


def grade(
    streamed: Any,
    hits: list[Any],
    ablation: str | None = None,
) -> tuple[Confidence, list[CitationProblem]]:
    """按引用校验结果给出置信度；无引用消融不执行引用校验。"""
    answer = streamed.result["answer"]
    if ablation == "no_cite":
        level = "medium" if streamed.from_llm and answer.strip() else streamed.result["confidence"]
        return Confidence(level=level, reason=common.confidence_reason(level)), []
    citation_texts = {index: hit["text"] for index, hit in enumerate(hits, 1)}
    problems = _state()["service"].verify(answer, citation_texts)
    sentences = split_sentences(answer)
    sentence_count = max(1, len(sentences))
    verifiable = [s for s in sentences if len(re.sub(r"\[\d+\]", "", s).strip()) >= 12]
    if streamed.from_llm:
        if "没查到" in answer or not cited_indices(answer):
            level = "low"
        elif not verifiable:
            # 没有可校验的事实陈述（极短回答），不能评"高可信"
            level = "low"
        elif not problems:
            level = "high"
        elif len(problems) <= max(1, sentence_count // 2):
            level = "medium"
        else:
            level = "low"
    else:
        level = streamed.result["confidence"]
        if len(problems) > max(1, sentence_count // 2):
            level = "low"
    return Confidence(level=level, reason=common.confidence_reason(level)), problems


def finalize_answer(
    streamed: Any, hits: list[Any], ablation: str | None = None,
) -> tuple[str, Confidence, list[CitationProblem], list[Citation]]:
    """校验原文后再移除孤立编号，不能提前清洗而丢失校验问题。"""
    answer = streamed.result["answer"]
    confidence, problems = grade(streamed, hits, ablation)
    citations = build_citations(hits, answer, problems, ablation)
    allowed = {c.idx for c in citations}
    answer = re.sub(r"\[(\d+)\]", lambda m: m[0] if int(m[1]) in allowed else "", answer).strip()
    if getattr(streamed, "truncated", False):
        confidence = Confidence(level="low", reason="回答中断，请重试")
    elif ablation not in {"no_cite", "no_retrieval"}:
        if not citations:
            confidence = Confidence(level="low", reason="没有可核实的引用")
        elif is_refusal(answer):
            level = "low" if problems and confidence.level == "low" else "medium"
            confidence = Confidence(level=level, reason="仅部分事项查到依据")
    return answer, confidence, problems, citations


def generation_source_of(streamed: Any, ablation: str | None) -> Literal["llm", "extractive", "direct"]:
    """判定本次回答的来源，供评测区分模型回答与抽取式兜底。"""
    if ablation == "no_retrieval" and streamed.from_llm:
        return "direct"
    return "llm" if streamed.from_llm else "extractive"


def sse(event: str, data: Any) -> str:
    """构造一条 SSE 事件。"""
    import json

    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def problems_out(problems: list[CitationProblem]) -> list[CitationProblemOut]:
    """把校验问题转成响应模型。"""
    return [CitationProblemOut(sentence=item["sentence"], reason=item["reason"]) for item in problems]

