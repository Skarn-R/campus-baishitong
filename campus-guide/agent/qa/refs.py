# -*- coding: utf-8 -*-
"""出处编号的识别与规范化。模型可能写成 [citation：1]、【引用: 16】、[1,2] 等变体，统一改写成 [n]。"""
from __future__ import annotations

import re

# 可选前缀（大小写不敏感）+ 编号列表 + 半角或中文方括号；(?!\() 排除 Markdown 链接 [1](url)
REF_VARIANT = re.compile(
    r"[\[【]\s*(?:(?i:citation|cite|ref|source|引用|来源|出处|参考|资料)\s*[:：]?\s*)?"
    r"(\d+(?:\s*[,，、]\s*\d+|\s+\d+)*)\s*[\]】](?!\()"
)


def normalize_refs(text: str) -> str:
    """把出处变体改写成规范的 [n]；多个编号写成 [1][2]。"""
    return REF_VARIANT.sub(
        lambda m: "".join(f"[{int(n)}]" for n in re.findall(r"\d+", m.group(1))), text)


def strip_refs(text: str) -> str:
    """去掉出处标记（用于历史对话，历史不作证据）。"""
    return REF_VARIANT.sub("", text)
