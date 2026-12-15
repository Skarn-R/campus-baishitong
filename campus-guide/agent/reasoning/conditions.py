"""本地计算只判断单项门槛。用户数值、制度原文和推导结果分别保留。"""
from datetime import date
from decimal import Decimal
import re

from kb.versions import business_date
from retrieval.relations import bounds

_WINDOW = re.compile(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日\s*[至到—~-]+\s*(?:(\d{1,2})月)?(\d{1,2})日")


def expired_window(text: str, title: str, today: date | None = None) -> str:
    for line in re.split(r"[。\n]", text):
        match = _WINDOW.search(line)
        if not match or not re.search(r"申请|报名|提交|办理|受理", line):
            continue
        years = set(re.findall(r"20\d{2}(?=年)", title))
        year = match[1] or (next(iter(years)) if len(years) == 1 else None)
        if not year:  # 年级不能直接解释为办理年份。
            continue
        try:
            start = date(int(year), int(match[2]), int(match[3]))
            end = date(int(year), int(match[4] or match[2]), int(match[5]))
        except ValueError:
            continue
        if start <= end < (today or business_date()):
            return f"该资料列明的办理期（{match[0]}）已结束"
    return ""


def comparisons(query: str, source: str, subject: str = "") -> list[str]:
    if re.search(r"除外|不适用|不包括|除非", source) or re.search(
        r"不足|不到|不是|超过|大约|至少|假如|如果|左右|[<>≤≥]", query
    ):
        return []
    # 多个数值仅在原文清楚列出同一组关系且输入能按主体唯一绑定时合并。
    connectors = re.findall(r"且|并且|同时满足|同时符合|或者|或|任选其一", source)
    rules = bounds(source)
    if len(rules) > 1 and connectors and not any(r.result for r in rules):
        modes = {"或" if "或" in word or "任选" in word else "且" for word in connectors}
        if len(modes) != 1 or len({r.subject for r in rules}) != len(rules):
            return []
        checks = []
        for rule in rules:
            if not rule.unit:
                return []
            values = re.findall(re.escape(rule.subject) + r"(?:成绩|是|为|考了|\s)*(\d+(?:\.\d+)?)"
                                + re.escape(rule.unit), query)
            if len(values) != 1:
                return []
            checks.append(rule.accepts(Decimal(values[0])))
        mode = modes.pop()
        passed = all(checks) if mode == "且" else any(checks)
        detail = mode.join(f"“{r.quote}”" for r in rules)
        return [f"按你提供的数值，{'满足' if passed else '不满足'}这组要求：{detail}"]
    amounts = re.findall(r"(?<![\d.-])(\d+(?:\.\d+)?)\s*(分|元|岁|学分|天|次|%)", query)
    if len(amounts) != 1:
        return []
    number, unit = amounts[0]
    candidates = [rule for rule in rules
                  if rule.unit == unit and (rule.subject in query or rule.subject == subject)]
    if len({rule.subject for rule in candidates}) != 1:
        return []
    # 同组递进档次只展示达到的最高门槛，尚未达标时展示最低档。
    if len(candidates) > 1 and all(r.result and r.op in {"以上", "不低于", "至少", "不少于"} for r in candidates):
        passed = [rule for rule in candidates if rule.accepts(Decimal(number))]
        candidates = [max(passed, key=lambda r: r.value) if passed else min(candidates, key=lambda r: r.value)]
    results = []
    for rule in candidates:
        verdict = "达到" if rule.accepts(Decimal(number)) else "未达到"
        outcome = f"（对应认定为{rule.result}）" if rule.result and rule.accepts(Decimal(number)) else ""
        results.append(f"按你提供的{number}{unit}，{verdict}“{rule.quote}”这一项要求{outcome}")
    return list(dict.fromkeys(results))


def alternatives(source: str) -> list[str]:
    """只从同一明确分档的原文中提取备选对象，排除同时满足型条款。"""
    if re.search("同时满足|同时符合|缺一不可", source):
        return []
    subjects = [r.subject for r in bounds(source) if r.result and 2 <= len(r.subject) <= 32]
    return list(dict.fromkeys(subjects))


def shared_limits(source: str) -> list[str]:
    return [line for line in re.split(r"[。\n]", source)
            if line.startswith(("以上", "上述", "所有")) and re.search("必须|均须|有效期", line)]


def tier_lines(source: str) -> list[str]:
    """原文明确分档时整组保留，避免模型删掉不含数字的同级条件。"""
    lines = [line for line in re.split(r"[。\n]", source)
             if any(rule.result for rule in bounds(line)) and re.search("条件|要求", line)]
    return lines + shared_limits(source) if len(lines) >= 2 else []
