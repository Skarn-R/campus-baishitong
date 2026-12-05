# -*- coding: utf-8 -*-
"""检索层：引用校验。

逐句检查答案的事实是否有对应原文支撑，支撑不足的句子进入 problems。
"""
from __future__ import annotations

from typing import TypedDict


class CitationProblem(TypedDict):
    """一条引用校验问题。"""

    sentence: str
    """被判定为无引用或支撑不足的句子。"""
    reason: str
    """判定原因。"""


def split_sentences(text: str) -> list[str]:
    """把答案切成句子，保留句末标点。

    Args:
        text: 待切分的答案文本。

    Returns:
        句子列表。

    Raises:
        TypeError: 输入不是字符串。
    """
    # TODO: 待实现
    raise NotImplementedError


def verify_citations(
    answer: str,
    citations: dict[int, str],
) -> list[CitationProblem]:
    """校验答案中每句话的引用支撑度。

    Args:
        answer: 含 [n] 标注的答案文本。
        citations: 引用编号到原文片段的映射。

    Returns:
        支撑不足或缺少引用的句子列表；全部通过时为空列表。

    Raises:
        ValueError: citations 为空或编号不连续。
    """
    # TODO: 待实现
    raise NotImplementedError
