# -*- coding: utf-8 -*-
"""回答正文的显示格式化：出处编号转为灰色上标，不改动后端核验结果。

本模块不依赖 Streamlit，供 chat.py、app.py、guide.py 与 source_cards.py 共用，避免互相导入。
出处变体的识别与 agent/qa/refs.py 保持一致；web/ 不直接导入业务模块，因此在此重复定义。
"""
from __future__ import annotations

import re

# 单个出处：可选前缀 + 编号列表 + 半角或中文方括号；(?!\() 排除 Markdown 链接 [1](url)
_SINGLE_REF = (
    r"[\[【]\s*(?:(?i:citation|cite|ref|source|引用|来源|出处|参考|资料)\s*[:：]?\s*)?"
    r"\d+(?:\s*[,，、]\s*\d+|\s+\d+)*\s*[\]】](?!\()"
)
# 相邻的一组出处（中间允许空格）合并为一个上标，前导空格一并去掉
_REF_GROUP = re.compile(rf"[ \t]*{_SINGLE_REF}(?:[ \t]*{_SINGLE_REF})*")
_NUMBER = re.compile(r"\d+")
# 去掉出处后，句号等中文标点前可能残留空格
_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+(?=[。，、；：！？])")
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SEPARATOR = "˒"


def to_superscript(n: int | str) -> str:
    """把编号转为 Unicode 上标数字，例如 12 -> ¹²。"""
    return str(int(n)).translate(_SUPERSCRIPT)


def _superscript_group(match: re.Match[str]) -> str:
    numbers = list(dict.fromkeys(str(int(n)) for n in _NUMBER.findall(match.group(0))))
    return f":gray[{_SEPARATOR.join(to_superscript(n) for n in numbers)}]"


def format_answer(text: str) -> str:
    """把正文中的出处编号替换为灰色上标，例如 `20元 [1]。` -> `20元:gray[¹]。`。表格与链接结构保留。"""
    text = _REF_GROUP.sub(_superscript_group, text or "")
    return _SPACE_BEFORE_PUNCT.sub("", text)
