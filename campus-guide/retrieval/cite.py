# -*- coding: utf-8 -*-
"""检索层：按事实分句逐块核实出处。"""
from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NotRequired, TypedDict

from retrieval.relations import compatible
from retrieval.text import split_sentences, tokenize


class CitationProblem(TypedDict):
    """一条引用校验问题。idx 只用于内部过滤不受支持的块。"""

    sentence: str
    reason: str
    idx: NotRequired[int]


_REF = re.compile(r"\[(\d+)\]")
_END_REFS = re.compile(r"(?:\[\d+\][ \t、,，]*)+[。！？!?]*$")
_LIST_PREFIX = re.compile(r"^\d+(?:\.\s+|、)")
_REFUSAL = re.compile(
    r"(?:没(?:有)?|未(?:能)?|无法)(?:查到|查出|找到|检索到|查询到|确认|确定|核实|获知)"
    r"|(?:查|找|检索)不到|不清楚|不知道|暂无(?:相关|明确|具体|资料|依据|信息|规定)"
    r"|(?:材料|资料|文件|规定|文档|通知|原文)(?:中|里)?(?:并)?(?:没(?:有)?|未)(?:明确|提供|说明|提及|写明|给出|列出|规定|包含)"
    r"|(?:未|无法|没有)提供(?:相关|明确|具体|该项)|(?:资料|材料|依据|信息)不足"
)


def is_refusal(text: str) -> bool:
    """是否含有局部拒答话术；不能据此判定整个回答都没有事实。"""
    return bool(_REFUSAL.search(text))


# 不把“一般”“统一”等普通词中的单字当成事实数字。
_DIGITS = dict(zip("零〇一二两三四五六七八九", "001223456789"))
_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}
_CN_NUMBER = re.compile(r"[零〇一二两三四五六七八九十百千万]+(?:点[零〇一二三四五六七八九]+)?")
_MEASURE = re.compile(r"\s*(?:个工作日|工作日|分钟|小时|个月|学期|年|月|日|天|周|时|点|分|秒|元|角|号|楼|层|次|级|个|份|张|人|条|章|室|%|％)")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_OBLIGATION = (
    ("negative", re.compile(r"不需要|无需|不必|免于|免交|免提交")),
    ("prohibited", re.compile(r"不得|禁止|不允许|不可")),
    ("required", re.compile(r"必须|务必|应当|应在|应提交|应提供|应办理|须|需要")),
    ("optional", re.compile(r"可以|允许|可申请|可办理|可提交")),
)
_LIMITS = (
    re.compile(r"不超过|最多|上限|最高|以内|以下|至多|不高于"),
    re.compile(r"不低于|最少|下限|最低|以上|至少"),
)
_CONDITIONS = re.compile(r"仅限|仅适用|仅对|只适用|除非|除外|不适用|符合.{1,20}条件|因[病事灾]")


def _obligation(text: str) -> str | None:
    return next((kind for kind, pattern in _OBLIGATION if pattern.search(text)), None)


def _consistent_scope(claim: str, source: str) -> bool:
    action = _obligation(claim)
    if action and action != _obligation(source):
        # 无限定词的原文有时在陈述办理材料，允许普通的“需要”转述。
        if _obligation(source) or action != "required":
            return False
    if _numbers(claim) and any(bool(rule.search(claim)) != bool(rule.search(source)) for rule in _LIMITS):
        return False
    if _CONDITIONS.search(source) and not _CONDITIONS.search(claim):
        return False
    return True


def _supporting_fragments(source: str) -> list[str]:
    # 不让同一块的其他条款给当前句补齐实体、否定词或金额。
    return [part.strip() for part in re.split(r"[。！？；;\n]", source) if part.strip()]


def _chinese_number(match: re.Match[str]) -> str:
    raw = match.group()
    if len(raw) == 1 and raw in _DIGITS and not _MEASURE.match(match.string, match.end()):
        if not match.string[:match.start()].endswith(("第", "周", "星期")):
            return raw
    integer, _, fraction = raw.partition("点")
    if not any(ch in _UNITS for ch in integer):
        result = "".join(_DIGITS[ch] for ch in integer)
    else:
        total = section = digit = 0
        for ch in integer:
            if ch in _DIGITS:
                digit = int(_DIGITS[ch])
            elif ch == "万":
                total = (section + digit) * 10000
                section = digit = 0
            else:
                section += (digit or 1) * _UNITS[ch]
                digit = 0
        result = str(total + section + digit)
    if fraction:
        result += "." + "".join(_DIGITS[ch] for ch in fraction)
    return result


def _normalize(text: str) -> str:
    text = _CN_NUMBER.sub(_chinese_number, text)
    # 小数去尾零，不用浮点数，以保留电话等数字串的前导零。
    text = re.sub(r"\d+\.\d+", lambda m: m.group().rstrip("0").rstrip("."), text)
    return re.sub(r"(?<=\d)\s*天", "日", text)


def _numbers(text: str) -> set[tuple[str, str]]:
    facts = set()
    for match in _NUMBER.finditer(text):
        unit = _MEASURE.match(text, match.end())
        facts.add((match.group(), unit.group().strip() if unit else ""))
    return facts


def _claims(answer: str) -> Iterator[tuple[str, list[int]]]:
    """只在同一完整句内向前复用末尾标注；明确标注和拒答都是边界。"""
    # “甲。[1]乙。[2]”等价于“甲[1]。乙[2]。”，不能把两句拼成一组。
    answer = re.sub(r"([。！？!?])([ \t]*(?:\[\d+\][ \t]*)+)", r"\2\1", answer)
    for sentence in re.split(r"\n|(?<=[。！？!?])", answer):
        parts = re.split(r"[；;]", sentence.strip())
        tail = _END_REFS.search(parts[-1])
        shared = list(dict.fromkeys(map(int, _REF.findall(tail.group())))) if tail else []
        pending = []
        for position, part in reversed(list(enumerate(parts))):
            # 逗号仅在有拒答话术时作为局部边界，普通并列事实保留完整语境。
            fragments = re.split(r"[，,]", part) if is_refusal(part) else [part]
            for fragment in reversed(fragments):
                plain = _REF.sub("", fragment).strip()
                if is_refusal(plain) or re.match(r"^(?:建议|请)(?:你|您)?(?:直接)?咨询", plain):
                    shared = []
                    continue
                indexes = list(dict.fromkeys(map(int, _REF.findall(fragment))))
                if indexes and position != len(parts) - 1:
                    shared = []
                pending.append((plain, indexes or shared))
        yield from reversed(pending)


def _check(answer: str, citations: dict[int, str]) -> tuple[set[int], list[CitationProblem]]:
    problems: list[CitationProblem] = []
    supported: set[int] = set()
    for plain, indexes in _claims(answer):
        if not indexes:
            if len(plain) >= 12:
                problems.append({"sentence": plain[:80], "reason": "没有标注出处"})
            continue
        claim = _normalize(_LIST_PREFIX.sub("", plain))
        numbers = _numbers(claim)
        tokens = set(tokenize(claim))
        for index in indexes:
            source = _normalize(citations.get(index, ""))
            if not source:
                reason = "引用编号无效"
            elif not compatible(plain, citations[index]):
                reason = "支撑不足(主体、门槛或结果不符)"
            elif not numbers.issubset(_numbers(source)):
                reason = "支撑不足(数字不符)"
            else:
                common = tokens.intersection(tokenize(source))
                overlap = len(common) / max(1, len(tokens))
                # 单独命中数字、单位或通用时限不足以证明来源相关。
                generic = {"日内", "天内", "钟内", "以内", "之内", "以上", "以下", "应在", "须在", "内提", "提交", "办理", "内办", "内完", "完成"}
                topical = any(not t.isdigit() and not _MEASURE.fullmatch(t) and t not in generic for t in common)
                exact = claim.strip(" 。！？!?")
                fragments = _supporting_fragments(source)
                matches_scope = any(
                    numbers.issubset(_numbers(fragment)) and _consistent_scope(claim, fragment)
                    and len(tokens.intersection(tokenize(fragment))) / max(1, len(tokens)) >= .34
                    for fragment in fragments
                )
                if matches_scope and (topical or (tokens and exact in source and not _NUMBER.fullmatch(exact))):
                    supported.add(index)
                    continue
                reason = f"支撑不足({overlap:.2f})" if matches_scope else "支撑不足(条款条件、义务或数字范围不符)"
            problems.append({"sentence": plain[:80], "reason": reason, "idx": index})
    return supported, problems


def verify_citations(answer: str, citations: dict[int, str]) -> list[CitationProblem]:
    """短句可不标注，但标注的出处必须逐块通过核实。"""
    return _check(answer, citations)[1]


def verify_section(answer: str, evidence: dict[int, str]) -> tuple[list[str], list[CitationProblem]]:
    """逐句核验当前事项。只发布有明确出处的事实，短句也必须有引用。"""
    accepted = []
    problems: list[CitationProblem] = []
    # 上游可能把出处写在句号之后。先归回前句，避免把编号交给后一条事实。
    answer = re.sub(r"([。！？!?])([ \t]*(?:\[\d+\][ \t]*)+)", r"\2\1", answer)
    for sentence in split_sentences(answer):
        indices, issues = _check(sentence, evidence)
        if issues:
            problems.extend(issues)
        elif indices and not is_refusal(sentence) and set(map(int, _REF.findall(sentence))) <= indices:
            accepted.append(sentence)
        elif not is_refusal(sentence):
            problems.append({"sentence": sentence[:80], "reason": "本事项缺少有效出处"})
    return accepted, problems


def verified_indices(answer: str, citations: dict[int, str], problems: list[CitationProblem]) -> set[int]:
    """只保留有事实支撑且未在其他事实中被误用的编号；拒答不贡献引用。"""
    supported, issues = _check(answer, citations)
    return supported - {p["idx"] for p in (*issues, *problems) if "idx" in p}
