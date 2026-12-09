# -*- coding: utf-8 -*-
"""检索层：引用校验。"""
from __future__ import annotations

import re
from typing import TypedDict

from retrieval.text import split_sentences, tokenize


class CitationProblem(TypedDict):
    """一条引用校验问题。"""

    sentence: str
    reason: str


# 数字（含小数）模式；用于金额、时限、电话等编造检查
_NUM_PATTERN = re.compile(r"\d+(?:\.\d+)?")
_NOISE_NUMBERS = {"110", "120", "119"}


def _normalize_number(raw: str) -> str:
    """"5.0" 与 "5" 彆为一致。"""
    try:
        value = float(raw)
        if value == int(value):
            return str(int(value))
        return str(value)
    except ValueError:
        return raw


def _extract_numbers(text: str) -> set[str]:
    return {_normalize_number(m) for m in _NUM_PATTERN.findall(text)}


def _numbers_supported(sentence: str, source: str) -> bool:
    """句子里的数字必须出现在被引块中；被引块没有任何数字时放过。"""
    nums = {n for n in _extract_numbers(sentence) if n not in _NOISE_NUMBERS}
    if not nums:
        return True
    source_nums = _extract_numbers(source)
    if not source_nums:
        return True
    return bool(nums & source_nums)


def verify_citations(
    answer: str,
    citations: dict[int, str],
) -> list[CitationProblem]:
    """校验答案中每句话的引用支撑度：出处标注、词面重合、数字一致性。"""
    problems: list[CitationProblem] = []
    for sentence in split_sentences(answer):
        plain = re.sub(r"\[\d+\]", "", sentence).strip()
        if len(plain) < 12:
            continue
        indexes = [int(value) for value in re.findall(r"\[(\d+)\]", sentence)]
        if not indexes:
            problems.append({"sentence": plain[:80], "reason": "没有标注出处"})
            continue
        # 数字一致性：句子里的数字必须能在某个被引块里找到
        sources = [citations.get(idx, "") for idx in indexes]
        if any(sources) and not any(_numbers_supported(plain, src) for src in sources if src):
            problems.append({"sentence": plain[:80], "reason": "支撑不足(数字不符)"})
            continue
        sentence_tokens = set(tokenize(plain))
        if not sentence_tokens:
            continue
        best = 0.0
        for index in indexes:
            source = citations.get(index, "")
            if not source:
                continue
            source_tokens = set(tokenize(source))
            if source_tokens:
                best = max(best, len(sentence_tokens & source_tokens) / len(sentence_tokens))
        if best < 0.34:
            problems.append({"sentence": plain[:80], "reason": f"支撑不足({best:.2f})"})
    return problems
