"""按子问题收集、过滤与分配证据。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import config
from agent.query_planner import OTHER_EXPENSE, QueryTask
from retrieval.hybrid import SearchHit
from retrieval.service import RetrievalService
from retrieval.text import tokenize


@dataclass
class TaskEvidence:
    task: QueryTask
    hits: list[SearchHit]
    missing_amount: bool = False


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
    expense = OTHER_EXPENSE.search(task.topic)
    if expense and expense.group() not in text:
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


def allocate_evidence(groups: list[TaskEvidence]) -> list[SearchHit]:
    selected = balanced_hits([item.hits for item in groups], config.smart_max_evidence())
    retained = {hit["chunk_id"] for hit in selected}
    for item in groups:
        item.hits = [hit for hit in item.hits if hit["chunk_id"] in retained]
    return selected
