# -*- coding: utf-8 -*-
"""多轮历史：规范化、截断与澄清计数。历史只用于理解指代，不是证据。"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, Field

from agent.qa.guard import blocked
from agent.qa.refs import strip_refs

ASSISTANT_CHARS = 400
USER_CHARS = 800

_TAIL_LINE = re.compile(r"^\s*【(?:追问|向导)】.*$", re.M)
# 只认明确表达“不要再问”的说法；“全部”“完整”常出现在正常提问里，不算
_DIRECT = re.compile(r"直接回答|直接说|直接告诉|别问了|不用问|都可以|随便|不清楚|不知道")


class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)
    status: str | None = None


def _as_turn(item: Any) -> tuple[str, str, str | None]:
    if isinstance(item, dict):
        return item.get("role", ""), item.get("content", "") or "", item.get("status")
    return item.role, item.content or "", getattr(item, "status", None)


def _clean(role: str, content: str) -> str:
    if role == "assistant":
        content = _TAIL_LINE.sub("", strip_refs(content))
        limit = ASSISTANT_CHARS
    else:
        limit = USER_CHARS
    return content.strip()[:limit]


def normalize(history: Iterable[Any] | None, *, max_turns: int, max_chars: int) -> list[dict[str, str]]:
    """取最近 max_turns 轮（一问一答一轮），由新到旧累计字符，按时间顺序返回。"""
    turns: list[tuple[str, str, str | None]] = []
    skip_reply = False
    for item in history or []:
        role, content, status = _as_turn(item)
        if role == "user" and blocked(content):
            skip_reply = True  # 被拦截的用户轮及紧随其后的助手轮都不再发给模型
            continue
        if skip_reply and role == "assistant":
            skip_reply = False
            continue
        skip_reply = False
        turns.append((role, content, status))
    turns = turns[-max(0, max_turns) * 2:] if max_turns > 0 else []
    kept: list[dict[str, str]] = []
    total = 0
    for role, content, _ in reversed(turns):
        text = _clean(role, content)
        if role not in {"user", "assistant"} or not text:
            continue
        if total + len(text) > max_chars:
            break
        total += len(text)
        kept.append({"role": role, "content": text})
    kept.reverse()
    return kept


def clarify_streak(history: Iterable[Any] | None) -> int:
    """末尾连续澄清的助手轮数；中间的用户轮不打断，非澄清助手轮终止。"""
    count = 0
    for role, _, status in reversed([_as_turn(item) for item in (history or [])]):
        if role != "assistant":
            continue
        if status != "clarify":
            break
        count += 1
    return count


def wants_direct(query: str) -> bool:
    """用户明确要求直接回答时不再澄清。"""
    return bool(_DIRECT.search(query or ""))
