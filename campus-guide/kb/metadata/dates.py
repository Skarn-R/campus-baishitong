"""制度日期标准化、期限计算及有效期语义识别。"""
import calendar
import re
from datetime import date, timedelta

_DIGITS = str.maketrans("〇零一二两三四五六七八九", "001223456789")
_NUM = r"[0-9零〇一二两三四五六七八九十]"
DATE = rf"{_NUM}{{4}}[年./-]{_NUM}{{1,3}}[月./-]{_NUM}{{1,3}}[日号]?"
RANGE = re.compile(rf"有效期(?:限)?(?:为|:)?自?({DATE})起?(?:至|到|—|~|-)({DATE})")
EXPIRATION = re.compile(rf"(?:失效(?:时间|日期|日)|废止日期)(?:为|:)?({DATE})|自?({DATE})起?(?:失效|废止)")
UNTIL = re.compile(rf"(?:有效期(?:限)?|有效)(?:为|:)?(?:截至|截止至?|至|到)({DATE})")
PERMANENT = re.compile(r"长期有效|永久有效|有效期不限")
DURATION = re.compile(rf"有效期(?:限)?(?:为|:)?({_NUM}{{1,4}})个?(年|月|日|天)(?!{_NUM})")
EFFECTIVE = re.compile(
    rf"(?:生效|施行|执行|实施)(?:日期|时间|日)(?:为|:)?({DATE})|(?:自|于|从)?({DATE})起?(?:正式)?(?:施行|生效|执行|实施)"
)
ISSUED = re.compile(rf"(印发|发布|公布)(?:时间|日期|日)(?:为|:)?({DATE})|({DATE})(印发|发布|公布)")
RELATIVE = re.compile(r"自(印发|公布|发布)(?:之日|当天|当日)起?(?:施行|生效|执行|实施)")
_UNRELATED = re.compile(
    r"报名|申报|提交|缴费|考试时间|活动结束|受理|申请期限|证件有效|许可证有效|附件|原《|旧版|原(?:办法|规定|文件)"
    r"|其中第[零〇一二三四五六七八九十百0-9]+条|本条(?:款)?(?:自|有效期)"
)


def number(value: str) -> int:
    digits = value.translate(_DIGITS)
    if "十" in digits:
        tens, ones = digits.split("十")
        if len(tens) > 1 or len(ones) > 1:
            raise ValueError("数字格式无效")
        return int(tens or "1") * 10 + int(ones or "0")
    return int(digits)


def parse_date(value: str) -> date:
    year, month, day = re.split(r"[年月./-]", value.rstrip("日号"))
    return date(number(year), number(month), number(day))


def add_period(start: date, amount: int, unit: str) -> date:
    if amount <= 0:
        raise ValueError("有效期须大于零")
    if unit in {"日", "天"}:
        return start + timedelta(days=amount)
    # 月末日期落在较短的月份时，取目标月最后一天。
    months = amount * 12 if unit == "年" else amount
    year, offset = divmod(start.year * 12 + start.month - 1 + months, 12)
    month = offset + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def unrelated(text: str) -> bool:
    return bool(_UNRELATED.search(text))


def expiry_value(text: str) -> tuple[date | None, str] | None:
    if unrelated(text):
        return None
    match = EXPIRATION.search(text)
    if match:
        return parse_date(match[1] or match[2]), ""
    interval = RANGE.search(text)
    until = UNTIL.search(text)
    if interval or until:
        last = parse_date(interval[2] if interval else until[1])
        if "不含" in text:
            return last, "原文不含截止日"
        return last + timedelta(days=1), "按包含截止日处理，次日起失效"
    if PERMANENT.search(text):
        return None, "原文明确长期有效"
    return None


def effective_value(text: str) -> date | None:
    match = EFFECTIVE.search(text)
    if match:
        return parse_date(match[1] or match[2])
    interval = RANGE.search(text)
    return parse_date(interval[1]) if interval else None
