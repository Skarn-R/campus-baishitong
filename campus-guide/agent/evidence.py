"""按子问题收集、过滤与分配证据。"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import config
from agent.query_planner import QueryTask
from retrieval.document_view import Passage, clean
from retrieval.hybrid import SearchHit
from retrieval.service import RetrievalService
from retrieval.text import tokenize


@dataclass
class TaskEvidence:
    task: QueryTask
    hits: list[SearchHit]
    missing_amount: bool = False
    items: tuple[Passage, ...] = ()
    declared_total: int | None = None
    subject: str = ""
    user_input: str = ""
    clarification_count: int = 0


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


def relevant(task: QueryTask, hit: SearchHit) -> bool:
    if hit["score"] < config.refuse_score():
        return False
    # “申请”“材料”等通用词会使跨事项的短查询超过阈值。
    text = hit["doc_title"] + hit["section_path"] + hit["text"]
    # 未匹配具体事项时，保留问题中的限定语，避免仅凭相同办理动作跨领域取材。
    subject = re.sub(r"^(?:请问|我想|我要|如何|怎么|办理|可以|需要|帮我|咨询|\s)+", "", task.topic)
    qualifier = re.match(r"^([\u4e00-\u9fff]{2,8}?)(?:报销|补办|报备|登记|认定|申领)", subject)
    if not task.matter_id and qualifier and qualifier[1] not in text:
        return False
    generic = {"申请", "材料", "办理", "流程", "时间", "地点", "咨询", "需要", "怎么", "什么", "规定"}
    anchors = set(tokenize(task.topic)) - generic
    return not anchors or bool(anchors.intersection(tokenize(text)))


def retrieve_task(task: QueryTask, service: RetrievalService) -> TaskEvidence:
    if task.need_clarification:
        return TaskEvidence(task, [])
    best: dict[str, SearchHit] = {}
    for query in task.search_queries:
        for hit in service.search(query, top_k=config.top_k()):
            old = best.get(hit["chunk_id"])
            if relevant(task, hit) and (not old or hit["score"] > old["score"]):
                best[hit["chunk_id"]] = hit
    hits = sorted(best.values(), key=lambda hit: -hit["score"])
    missing_amount = bool(hits) and "amount" in task.requested_fields and not any(
        re.search(r"[0-9零一二三四五六七八九十百千万]+\s*元", hit["text"]) for hit in hits
    )
    if missing_amount and set(task.requested_fields) == {"amount"}:
        hits = []
    return TaskEvidence(task, hits, missing_amount)


def investigate(task: QueryTask, service: Any, original: str = "") -> TaskEvidence:
    """智能问答的宽召回；保留向导和资料检索原来的预算。"""
    if task.need_clarification:
        return TaskEvidence(task, [])
    queries = list(dict.fromkeys([*task.search_queries, original[:100]]))
    queries = [value for q in queries if (value := clean(q))]
    candidates: dict[str, SearchHit] = {}
    qualifier = task.model_copy(update={"topic": original[:60]}) if original else task
    for query in queries[:4]:
        for hit in service.search(query, top_k=20):
            text = clean(hit["text"])
            if not text or not (relevant(qualifier, hit) or relevant(task, hit)):
                continue
            key = hit["chunk_id"]
            if key not in candidates or hit["score"] > candidates[key]["score"]:
                candidates[key] = dict(hit, text=text, doc_title=clean(hit["doc_title"]),
                                       section_path=clean(hit["section_path"]))
    hits = sorted(candidates.values(), key=lambda h: -h["score"])[:60]
    docs = defaultdict(list)
    for hit in hits:
        docs[hit["doc_id"]].append(hit)
    reader = getattr(service.retrieval() if hasattr(service, "retrieval") else service, "reader", None)
    mode = task.reading
    if task.intent == "enumeration":
        mode = "siblings"
    elif task.intent in {"eligibility", "temporal", "procedure"} and mode == "hits":
        mode = "neighbors"
    expanded: list[Passage] = []
    if reader and mode != "hits":
        ranked = sorted(docs.values(), key=lambda d: -sum(h["score"] for h in d[:3]))
        for doc in ranked[:3]:
            group = reader.expand(doc[0]["doc_id"], {h["chunk_id"] for h in doc}, queries, mode)
            expanded.extend(group[:60 - len(expanded)])
    items = tuple(p for p in expanded if p.item and mode == "siblings")
    totals = [p.total for p in expanded if p.total]
    total = totals[0] if len(totals) == 1 else None
    if len({p.hit["doc_id"] for p in items}) > 1:
        # 多文档的编号和范围可能重叠，保留各文档来源，交给模型分别综述。
        items = ()
    if items:
        # 先保证完整清单及总述，再分配其他证据。不能用同块中下一章节的内容。
        hits = [p.hit for p in expanded if p.item or p.total]
    else:
        known = {h["chunk_id"] for h in hits}
        hits.extend(p.hit for p in expanded if p.hit["chunk_id"] not in known)
    missing = bool(hits) and "amount" in task.requested_fields and not any(
        re.search(r"[0-9零一二三四五六七八九十百千万]+\s*元", h["text"]) for h in hits)
    if missing and set(task.requested_fields) == {"amount"}:
        hits = []
    return TaskEvidence(task, hits[:60], missing, items, total)


def allocate_evidence(groups: list[TaskEvidence]) -> list[SearchHit]:
    count = sum(len(g.items) + 1 for g in groups if g.items)
    limit = min(60, config.smart_max_evidence() + count)
    selected = balanced_hits([item.hits for item in groups], limit)
    retained = {hit["chunk_id"] for hit in selected}
    for item in groups:
        item.hits = [hit for hit in item.hits if hit["chunk_id"] in retained]
    return selected
