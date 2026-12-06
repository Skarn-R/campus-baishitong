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


def verify_citations(
    answer: str,
    citations: dict[int, str],
) -> list[CitationProblem]:
    """校验答案中每句话的引用支撑度。"""
    problems: list[CitationProblem] = []
    for sentence in split_sentences(answer):
        plain = re.sub(r"\[\d+\]", "", sentence).strip()
        if len(plain) < 12:
            continue
        indexes = [int(value) for value in re.findall(r"\[(\d+)\]", sentence)]
        if not indexes:
            problems.append({"sentence": plain[:80], "reason": "没有标注出处"})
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
