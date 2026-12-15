"""发布部门候选。办理、解释单位不能直接认定为发布部门。"""
import re
from pathlib import Path

from kb.metadata.models import Candidate, Confidence

_FIELD = re.compile(r"^(?:发布部门|发布单位|发文机关|发文部门|印发单位|发文单位|制发机关)(?:[:|]|为)?(.+)$")
_UNIT = r"[\u4e00-\u9fff]{1,35}?(?:办公室|委员会|工作部|中心|大学|学校|学院|处|部|院|馆|办|局|室|科|组|委|会)"
_UNITS = rf"{_UNIT}(?:[、,]{_UNIT})*"
_SIGNATURE = re.compile(rf"({_UNITS})(?:联合(?:发文|印发|发布)|印发|发布)?$")
_TITLE = re.compile(rf"^({_UNITS})(?:关于|联合印发|联合发布|联合发文)")
_REFERENCE = re.compile(rf"(?:由|咨询[:]?|办理部门:|解释部门:)({_UNIT})(?:负责|解释|办理|$)")
_FILENAME = re.compile(rf"^({_UNIT})(?:关于|[-_—]|$)")
_PREFIX = re.compile(r"^(?:本|各|由|请|报送|送交|提交|咨询|联系|前往|到|在|原|负责)")
_PROSE = re.compile(r"须|应当|可以|需要|办理|申请|补办|负责|前往|咨询|交至|提交|送至|报送|联系|通知各")


def _names(value: str) -> str:
    parts = re.split(r"[、,;|]|(?<=[处院部馆局室办])(?:和|及)", value)
    return "、".join(dict.fromkeys(part for part in parts if part))


def department_candidate(line: str, index: int, page: int | None, *, at_end: bool) -> Candidate | None:
    if len(line) > 150:
        return None
    # 独立落款不接受正文句末标点和办理动作。“补办”“交至某处”易被误判为单位。
    signature = None if _PROSE.search(line) else _SIGNATURE.fullmatch(line)
    line = line.rstrip("。;")
    field = _FIELD.match(line)
    title = _TITLE.match(line)
    reference = _REFERENCE.search(line)
    confidence: Confidence = "high"
    if field:
        value = re.split(r"[。;]|,?(?=(?:生效|失效|发布|印发|实施)(?:日期|时间):?)", field[1])[0]
        reason = "明确的发文单位字段"
    elif reference:
        value = reference[1]
        reason = "正文中的解释或办理单位，仅供参考"
        confidence = "low"
    elif _PREFIX.match(line):
        return None
    elif title:
        value = title[1]
        reason = "发文标题或联合发文声明"
        confidence = "medium"
    elif signature and at_end:
        value = signature[1]
        reason = "文末独立落款"
    else:
        return None
    value = _names(value)
    if not value or len(value) > 120 or value in {"未知", "无", "待定", ":", "有效期"}:
        return None
    return Candidate(value=value, confidence=confidence, text=line, reason=reason, block_index=index, page=page)


def filename_candidate(filename: str) -> Candidate | None:
    match = _FILENAME.match(Path(filename).stem)
    if match:
        return Candidate(value=match[1], confidence="low", text=filename, reason="文件名，仅供参考")
    return None
