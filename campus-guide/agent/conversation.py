"""当前会话只传递理解指代所需的信息，旧回答不作为制度依据。"""
from __future__ import annotations

import re
from typing import Any

import config
from agent.sop.engine import SOPEngine


def resolve_context(query: str, context: dict[str, Any], engine: SOPEngine) -> dict[str, Any]:
    if not context:
        return {}
    active = context.get("active_topic", "")
    mentions = engine.matches(query)
    if len(mentions) > 1 or (mentions and mentions[0]["id"] != context.get("active_matter_id")):
        return {}
    if not re.search(r"^(那|这|还|它|如果|要|需|多久|哪|因|生病|怎么|多少|有|可以|来不及|提交|第|前者|后者)", query):
        if len(query) > 10 or mentions or "的" in query:
            return {}
    budget = config.context_chars()
    active = active[:min(320, budget)]
    budget -= len(active)
    turns = []
    for turn in reversed(context.get("recent_turns", [])[-config.context_turns():]):
        size = len(turn["query"]) + len(turn["topic"])
        if size > budget:
            break
        turns.append(turn)
        budget -= size
    return {"active_topic": active, "recent_turns": turns[::-1]} if active or turns else {}


def ambiguous_reference(query: str, context: dict[str, Any]) -> bool:
    return "、" in context.get("active_topic", "") and bool(
        re.match(r"^(那个|这个|它|那要|这要|要多久|需要什么)", query)
    )
