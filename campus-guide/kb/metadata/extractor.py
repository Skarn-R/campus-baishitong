"""复用结构化原文。只对匹配文本做归一化，保留可追溯的原文块序号。"""
import re
import unicodedata
from collections.abc import Iterator
from datetime import date
from pathlib import Path

from kb.metadata import dates
from kb.metadata.departments import department_candidate, filename_candidate
from kb.metadata.headers import Header, is_header_key
from kb.metadata.models import Candidate, Extraction, Suggestion
from kb.metadata.resolver import choose, resolve_dates
from kb.structure import Block


def _lines(block: Block) -> Iterator[str]:
    lines = block.text.splitlines()
    # 两列表格也可能是“字段 | 值”，此时按行读取。横向表格按列恢复。
    labels = {"部门", "发布部门", "发布单位", "发文机关", "生效日期", "失效日期", "印发日期", "有效期", "实施日期"}
    if block.kind == "table":
        cells = [s.strip() for s in lines[-1].split("|")] if lines else []
        if (len(cells) == 2 and (cells[0] in labels or is_header_key(cells[0]))
                and cells[1] not in labels and not is_header_key(cells[1])):
            yield f"{cells[0]}:{cells[1]}"
            return
        if len(lines) == 1 and len(cells) > 1:
            return
    if block.kind == "table" and len(lines) == 2:
        keys, cells = ([s.strip() for s in line.split("|")] for line in lines)
        if len(keys) == len(cells) and len(keys) > 1:
            for key, cell in zip(keys, cells, strict=True):
                if cell:
                    yield f"{key}:{cell}"
            return
    for line in lines:
        yield line.replace(" | ", ":") if block.kind == "table" else line


_SECTION = re.compile(r"^(?:第[零〇一二三四五六七八九十百\d]+[章节篇条]|[一二三四五六七八九十\d]+[、.]|【)")
_TITLE_ENDINGS = ("通知", "公告", "公示", "办法", "规定", "细则", "指南", "须知", "方案", "条例",
                  "简章", "手册", "指引", "章程", "流程", "常见问题")


def _title(blocks: list[Block], filename: str, header: Header, warnings: list[str]) -> Suggestion:
    if header.titles:
        return choose(header.titles, "标题", warnings)
    # 只检查文档开头，排除章节编号和正文小标题。
    for index, block in enumerate(blocks[:10]):
        if block.kind not in {"heading", "paragraph"}:
            continue
        line = block.text.split("\n", 1)[0].strip().strip("*").strip()
        if not 2 <= len(line) <= 300 or _SECTION.match(line):
            continue
        heading = block.kind == "heading" and block.level == 1
        if not heading and (index > 2 or not line.endswith(_TITLE_ENDINGS) or re.search(r"[:：。；;]", line)):
            continue
        item = Candidate(value=line, confidence="high" if heading else "medium",
                         reason="一级标题" if heading else "首段独立标题", text=line,
                         block_index=index, page=block.page)
        return choose([item], "标题", warnings)
    return Suggestion(value=Path(filename).stem[:300], source="filename", confidence="low",
                      reason="未找到可靠标题，采用原文件名")


def extract(blocks: list[Block], filename: str, uploaded: date, *,
            manual_expiration: date | None = None, manual_effective: date | None = None) -> Extraction:
    header = Header()
    departments: list[Candidate] = []
    endings: list[Candidate] = []
    starts: list[Candidate] = []
    warnings: list[str] = []
    periods: list[tuple[Candidate, int, str]] = []
    references: dict[str, list[Candidate]] = {}
    relative: dict[str, str] = {}
    clauses: list[tuple[str, Candidate]] = []
    for index, block in enumerate(blocks):
        for raw in _lines(block):
            if header.read(raw, index, block.page):
                continue
            line = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw)).replace("**", "")
            department = department_candidate(line, index, block.page, at_end=index >= len(blocks) - 3)
            if department:
                department.text = raw
                departments.append(department)
            for text in re.split(r"[。;,!?]", line):
                if not text or not re.search("生效|失效|废止|施行|执行|实施|有效|印发|发布|公布", text):
                    continue
                if dates.unrelated(text):
                    continue
                evidence = raw if len(raw) <= 500 else text[:500]
                item = Candidate(value=None, confidence="high", text=evidence, block_index=index, page=block.page)
                try:
                    end = dates.expiry_value(text)
                    if end:
                        value, reason = end
                        endings.append(item.model_copy(update={"value": value.isoformat() if value else None,
                                                                "reason": reason}))
                    duration = dates.DURATION.search(text)
                    if duration:
                        periods.append((item, dates.number(duration[1]), duration[2]))
                except (ValueError, OverflowError):
                    warnings.append("发现无效的失效日期或期限，请核对原文")
                if re.search("生效|施行|执行|实施|有效期|印发|发布|公布", text):
                    clauses.append((text, item))
    filename_match = filename_candidate(filename)
    if filename_match:
        departments.append(filename_match)
    warnings.extend(header.warnings)
    title = _title(blocks, filename, header, warnings)
    publication = choose(header.publication_candidates(), "发布日期", warnings)
    if publication.value:
        references["发布"] = publication.candidates
    department = choose(header.departments + departments, "发布部门", warnings)

    # 相对生效日必须与原文中同名的印发、发布、公布日期对应。
    for text, item in clauses:
        try:
            start = dates.effective_value(text)
            if start:
                starts.append(item.model_copy(update={"value": start.isoformat()}))
            issued = dates.ISSUED.search(text)
            if issued:
                issued_date = dates.parse_date(issued[2] or issued[3]).isoformat()
                references.setdefault(issued[1] or issued[4], []).append(item.model_copy(update={"value": issued_date}))
            anchor = dates.RELATIVE.search(text)
            if anchor:
                relative[anchor[1]] = item.text
        except ValueError:
            warnings.append("发现无效的生效或发文日期，请核对原文")
    for kind, clause in relative.items():
        if kind not in references:
            warnings.append(f"未找到与条款对应的{kind}日期")
        for item in references.get(kind, []):
            starts.append(item.model_copy(update={"confidence": "medium", "reason": clause}))
    effective = choose(header.effective + starts, "生效日期", warnings)
    for item, amount, unit in periods:
        if not effective.value:
            warnings.append("有效期限缺少原文起算日期，须核对失效日期")
            continue
        try:
            end_day = dates.add_period(date.fromisoformat(effective.value), amount, unit)
        except (ValueError, OverflowError):
            warnings.append("有效期限超出可计算范围")
            continue
        item.value = end_day.isoformat()
        item.confidence = "medium"
        item.reason = f"从 {effective.value} 起计算 {amount} {unit}"
        endings.append(item)
    expiration = choose(header.expiration + endings, "失效日期", warnings)
    result = Extraction(
        title=title, department=department, publish_date=publication, effective_date=effective, expiration_date=expiration,
        warnings=list(dict.fromkeys(warnings)),
    )
    resolve_dates(result, uploaded, manual_expiration, manual_effective)
    return result
