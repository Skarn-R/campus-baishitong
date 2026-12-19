# -*- coding: utf-8 -*-
"""检索层：单句轻量核验（引用编号合法、数字事实须出现在所引原文）。"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

_REF = re.compile(r"\[(\d+)\]")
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


def _chinese_number(match: re.Match[str]) -> str:
    raw = match.group()
    # 中文数字串仅在后接计量单位，或长度>=2 且含数位字（如“二十”“三百”）时算作数字事实；
    # 孤立的“百/千/万/十/一”（如“百事通”“一站式”）原样保留。
    if not _MEASURE.match(match.string, match.end()) and not (len(raw) >= 2 and any(ch in _UNITS for ch in raw)):
        if not (raw in _DIGITS and match.string[:match.start()].endswith(("第", "周", "星期"))):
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


_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3})")
_DATE_SEP = re.compile(r"(?<![\d.])(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?![\d])")
_DATE_CN = re.compile(r"(\d{4})\s*年\s*0*(\d{1,2})\s*月\s*0*(\d{1,2})\s*[日号]")


def _normalize(text: str) -> str:
    # 千分位逗号去掉；日期统一成“年月日”且去前导零，使 2025-09-01 与 2025年9月1日一致
    text = _THOUSANDS.sub("", text)
    text = _DATE_SEP.sub(lambda m: f"{m[1]}年{int(m[2])}月{int(m[3])}日", text)
    text = _DATE_CN.sub(lambda m: f"{m[1]}年{int(m[2])}月{int(m[3])}日", text)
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


@dataclass
class SentenceCheck:
    """单句轻量核验结果。"""

    verified: bool
    refs: list[int]  # 合法引用编号
    reason: str | None  # 未核验原因（中文短句）
    text: str  # 去掉非法编号后的句子


_MD_PREFIX = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+)")
_ORDINAL = re.compile(r"第(?:[一二三四五六七八九十]{1,3}|\d+)(?=[条款章节项步点、，,：:\s]|$)")


def check_sentence(sentence: str, sources: Mapping[int, str]) -> SentenceCheck:
    """引用编号必须合法，数字事实必须出现在所引原文中；无数字的句子放行。"""
    found = [int(m) for m in _REF.findall(sentence)]
    invalid = [n for n in dict.fromkeys(found) if n not in sources]
    text = sentence
    for n in invalid:
        text = text.replace(f"[{n}]", "")
    refs = [n for n in dict.fromkeys(found) if n in sources]
    reason = "引用编号无效" if invalid else None

    plain = _REF.sub("", text).replace("|", " ")
    plain = _ORDINAL.sub("", _LIST_PREFIX.sub("", _MD_PREFIX.sub("", plain)))
    claims = _numbers(_normalize(plain))
    if claims:
        if not refs:
            reason = reason or "缺少出处"
        else:
            facts = _numbers(_normalize("\n".join(sources[n] for n in refs)))
            digits = {value for value, _ in facts}
            if any((unit and (value, unit) not in facts) or (not unit and value not in digits)
                   for value, unit in claims):
                reason = reason or "数字与出处不一致"
    return SentenceCheck(verified=reason is None, refs=refs, reason=reason, text=text)
