# -*- coding: utf-8 -*-
"""检索层文本工具：归一化、分词、分句。"""
from __future__ import annotations

import re

CJK = r"一-鿿"
_re_cjk = re.compile(f"[{CJK}]+")
_re_word = re.compile(r"[a-zA-Z0-9]+")
_re_space = re.compile(r"[ \t　]+")


def normalize(text: str) -> str:
    """统一空白与换行。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _re_space.sub(" ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    """中文按单字 + 双字 bigram 切分，英文数字按整词切分。"""
    text = normalize(text).lower()
    tokens: list[str] = []
    for match in _re_cjk.finditer(text):
        run = match.group()
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    for match in _re_word.finditer(text):
        tokens.append(match.group())
    return tokens


def split_sentences(text: str) -> list[str]:
    """按中文标点与换行断句，保留句末标点。"""
    parts = re.split(r"(?<=[。！？；!?;])|\n", text)
    out: list[str] = []
    for part in parts:
        sentence = part.strip()
        if not sentence:
            continue
        if out and re.fullmatch(r"(\[\d+\][\s，。；、]*)+", sentence):
            out[-1] += sentence
        else:
            out.append(sentence)
    return out
