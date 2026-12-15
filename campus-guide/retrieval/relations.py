"""只提取有明确限定词的数值关系，区分前置认定结果和后续各项门槛。"""
from dataclasses import dataclass
from decimal import Decimal
import operator
import re

_COMPARE = {"不低于": operator.ge, "不少于": operator.ge, "至少": operator.ge, "以上": operator.ge,
            "超过": operator.gt, "高于": operator.gt, "不超过": operator.le, "不高于": operator.le,
            "最多": operator.le, "以下": operator.le, "低于": operator.lt, "小于": operator.lt}
_LIMIT = re.compile(r"(?P<subject>[\u4e00-\u9fffA-Za-z0-9]{2,50}?)"
                    r"(?P<op>不低于|不少于|至少|不超过|不高于|最多|超过|高于|低于|小于|达到|达)"
                    r"(?P<number>\d+(?:\.\d+)?)(?P<unit>分|元|岁|学分|年|天|次|%)?(?P<suffix>及?以[上下])?")
_RESULT = re.compile(r"(?:认定为|折算为|对应|计为)(\d+(?:\.\d+)?(?:分|元|学分))")


@dataclass(frozen=True)
class Bound:
    subject: str
    op: str
    value: Decimal
    unit: str
    result: str
    quote: str

    def accepts(self, value: Decimal) -> bool:
        return _COMPARE[self.op](value, self.value)


def bounds(source: str) -> list[Bound]:
    rules = []
    for line in re.split(r"[。\n]", source):
        result = _RESULT.search(line)
        for match in _LIMIT.finditer(line):
            op = (match["suffix"] or match["op"]).removeprefix("及")
            if op not in _COMPARE:
                continue
            subject = re.sub(r"^(?:并且|且|或者|或)", "", match["subject"])
            subject = re.sub(r"(?:总?成绩|分数)$", "", subject)
            if subject and not re.search("不得|不能|无需|除外|不适用", match[0]):
                rules.append(Bound(subject, op, Decimal(match["number"]), match["unit"] or "",
                                   result[1] if result and result.end() <= match.start() else "", match[0]))
    return rules


def compatible(claim: str, source: str) -> bool:
    """同一块中的数值不可跨主体、门槛或结果档次借用。"""
    if re.search(r"\d+:\d+", claim):
        # 编号条目的名称和营业时段可能分行，名称必须能独立回指。
        label = re.match(r"^(.{2,26}?)(?:的)?(?:供应|开放|营业|服务)时间", claim)
        if label and label[1] not in source:
            return False
    if not re.search(r"\d", claim):
        return True
    rules = bounds(source)
    if not rules:
        return True
    for asserted in bounds(claim):
        if not any((r.subject in asserted.subject or asserted.subject in r.subject)
                   and _COMPARE[asserted.op] == _COMPARE[r.op] and asserted.value == r.value
                   and asserted.unit == r.unit for r in rules):
            return False
    result = _RESULT.search(claim)
    if result:
        subjects = [r for r in rules if r.subject in claim]
        if subjects and not any(r.result == result[1] and r.quote in claim for r in subjects):
            return False
    return True
