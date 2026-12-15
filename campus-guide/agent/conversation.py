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
    restore = bool(re.search("刚才|之前|上次|回到|接着说", query))
    if len(mentions) > 1 or (not restore and mentions and mentions[0]["id"] != context.get("active_matter_id")):
        return {}
    if not restore and not context.get("pending_field") and not re.search(
        r"^(改成|记错|那|这|还|它|如果|要|需|多久|哪|因|生病|怎么|多少|有|可以|来不及|提交|第|前者|后者)", query
    ):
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
    if restore and turns:
        prior = next((turn for turn in turns if turn["topic"] != active and (
            turn["topic"] in query or any(m["name"] in turn["topic"] for m in mentions))), None)
        if prior:
            return {"active_topic": prior["topic"], "recent_turns": turns[::-1]}
    return {"active_topic": active, "recent_turns": turns[::-1],
            "pending_field": context.get("pending_field"),
            "clarification_count": context.get("clarification_count", 0)} if active or turns else {}


def ambiguous_reference(query: str, context: dict[str, Any]) -> bool:
    return "、" in context.get("active_topic", "") and bool(
        re.match(r"^(那个|这个|它|那要|这要|要多久|需要什么)", query)
    )


def clarification(query: str, pending: str | None, count: int) -> str | None:
    """追问只收集办理条件，用户要求直接阅读时结束追问。"""
    if count >= 2 or not pending or re.search("完整|全部|直接|不用问|不想说|不清楚", query):
        return None
    if re.search(r"姓名|账号|密码|号码|证件号|身份证|学号|工号|邮箱|电话|地址|微信|手机", pending):
        return None
    if re.fullmatch(r"[\u4e00-\u9fffA-Za-z ]{2,24}", pending):
        return pending
    return None
