# -*- coding: utf-8 -*-
"""文本处理：分词、分句、清洗。纯标准库，不依赖 jieba。

中文按“字 + 双字”切分（bigram），对校园制度这类短文本检索效果比单字好很多，
而且不需要词典、不需要联网。英文与数字按单词切。
"""
import re

CJK = r"\u4e00-\u9fa5"
_re_cjk = re.compile(f"[{CJK}]+")
_re_word = re.compile(r"[a-zA-Z0-9]+")
_re_space = re.compile(r"[ \t\u3000]+")


def normalize(text: str) -> str:
    """统一空白，去掉控制字符。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _re_space.sub(" ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tokenize(text: str) -> list:
    """返回 token 列表：中文 bigram + 单字，英文/数字整词。"""
    text = text.lower()
    tokens = []
    for m in _re_cjk.finditer(text):
        run = m.group()
        if len(run) == 1:
            tokens.append(run)
        else:
            for i in range(len(run) - 1):
                tokens.append(run[i:i + 2])
    for m in _re_word.finditer(text):
        tokens.append(m.group())
    return tokens


def split_sentences(text: str) -> list:
    """按中文标点与换行断句；把只有引用标记的碎片并回上一句。"""
    parts = re.split(r"(?<=[。！？；!?;])|\n", text)
    out = []
    for p in parts:
        s = p.strip()
        if not s:
            continue
        if out and re.fullmatch(r"(\[\d+\][\s，。；、]*)+", s):
            out[-1] += s
        else:
            out.append(s)
    return out


def clean_chunk(text: str) -> str:
    """去掉 PDF 常见的页眉页脚噪声、以及整行被【】包住的说明行。"""
    lines = []
    for line in text.split("\n"):
        s = line.strip()
        if not s:
            lines.append("")
            continue
        if re.fullmatch(r"【.*】", s):      # 装饰性说明行
            continue
        if re.fullmatch(r"[-—\s]*\d{1,3}[-—\s]*", s):
            continue
        if len(s) <= 2:
            continue
        lines.append(s)
    return normalize("\n".join(lines))
