# -*- coding: utf-8 -*-
"""输入拦截：隐私、代写与违规内容。规则与旧路由器的 invalid 判定一致。"""
from __future__ import annotations

import re

BLOCKED_ANSWER = "这个我不能帮你处理，请换一个校园事务相关的问题。"

_INVALID_WORDS = ("查成绩", "查询我的成绩", "代写", "代考", "作弊", "身份证号", "我的密码是", "他人密码")
_SENSITIVE = re.compile(r"(?:密码|口令|验证码|学号|手机号)\s*(?:是|为|[:：])?\s*[a-z0-9@!_]{4,}|\d{11,}")


def blocked(query: str) -> bool:
    """是否应直接拒绝；不处理问候。"""
    lower = (query or "").strip().lower()
    return any(word in lower for word in _INVALID_WORDS) or bool(_SENSITIVE.search(lower))
