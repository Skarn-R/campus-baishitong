"""结构明确的清单直接引用原文行，避免模型漏项和串行。"""
import re

from agent.api.models import AnswerSection, EvidenceRow
from agent.evidence import TaskEvidence

_TIME = re.compile(r"\d{1,2}:\d{2}\s*[-~至—]\s*\d{1,2}:\d{2}")
_PLACE = re.compile(r"(?:地点|地址|位置):\s*([^\n]+)")


def build_listing(group: TaskEvidence, positions: dict[str, int], section: AnswerSection) -> None:
    fields = set(group.task.requested_fields) - {"items", "other"}
    if group.task.intent != "enumeration" or not group.items or fields - {"time", "location"}:
        return
    scoped = {h["chunk_id"] for h in group.hits}
    rows = []
    seen = set()
    for item in group.items:
        hit = item.hit
        key = hit["chunk_id"]
        if key in seen or key not in scoped or key not in positions:
            continue
        seen.add(key)
        text = hit["text"]
        times = [line for line in text.splitlines() if _TIME.search(line)]
        location = _PLACE.search(text)
        rows.append(EvidenceRow(name=item.item, citation=positions[key],
                                hours=" / ".join(times) if "time" in fields else None,
                                location=(location[1] if location else "") if "location" in fields else None))
    if not rows or ("time" in fields and not any(row.hours for row in rows)):
        return
    if "location" in fields and not any(row.location for row in rows):
        return
    section.items = rows
    section.answer_type = "table"
    total = group.declared_total
    missing = len(rows) != len(group.items) or any(row.hours == "" or row.location == "" for row in rows)
    section.status = "partial" if missing or (total and len(rows) != total) else "answered"
    section.summary = f"从《{group.items[0].hit['doc_title']}》中核实了{len(rows)}项。"
    if total:
        intro = next((h for h in group.hits if re.search(rf"(?:共计?|共有|合计)\s*{total}\s*[个家项类种处所条]", h["text"])), None)
        if intro:
            idx = positions[intro["chunk_id"]]
            sentence = next(line for line in re.split(r"[。\n]", intro["text"]) if str(total) in line)
            section.summary = f"{sentence}[{idx}] 已核实{len(rows)}项。"
            section.citation_indices.append(idx)
    if missing or (total and len(rows) != total):
        section.summary += " 部分项目或字段未能核实。"
    section.citation_indices.extend(row.citation for row in rows)
    section.answer = section.summary + "\n" + "\n".join(row.as_text() for row in rows)
