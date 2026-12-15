"""按证据质量选择候选，缺省和冲突日期均保留推算原因。"""
from datetime import date, timedelta

from kb.metadata.models import Candidate, Extraction, Suggestion


def choose(candidates: list[Candidate], label: str, warnings: list[str]) -> Suggestion:
    ranks = {"high": 0, "medium": 1, "low": 2, "missing": 3}
    # 同值的重复页眉只保留最可靠的一处，避免把重复正文带入管理接口。
    unique: dict[str | None, Candidate] = {}
    for item in candidates:
        previous = unique.get(item.value)
        if previous is None or ranks[item.confidence] < ranks[previous.confidence]:
            unique[item.value] = item
    ordered = sorted(unique.values(), key=lambda item: ranks[item.confidence])
    if not ordered or ordered[0].confidence == "low":
        return Suggestion(candidates=ordered)
    best = ordered[0]
    if len({item.value for item in ordered if item.confidence != "low"}) > 1:
        warnings.append(f"{label}存在多个不同候选，请核对原文")
    return Suggestion(value=best.value, confidence=best.confidence, reason=best.reason,
                      candidates=ordered, source="derived" if best.confidence == "medium" else "extracted")


def resolve_dates(result: Extraction, uploaded: date, manual_expiration: date | None = None,
                  manual_effective: date | None = None) -> None:
    effective = result.effective_date
    # 发布日只作管理日期，不能作为没有明确起算依据的期限计算基准。
    if not effective.value and result.publish_date.value:
        effective.value = result.publish_date.value
        effective.source = "publication"
        effective.confidence = "medium"
        effective.reason = "未识别明确生效日，暂用发布日期管理，正式施行日须核对原文"
    if not effective.value:
        effective.value = uploaded.isoformat()
        effective.source = "default"
        effective.reason = "原文未识别出生效日期，采用北京时间上传日"
    expiration = result.expiration_date.value
    end = manual_expiration or (date.fromisoformat(expiration) if expiration else None)
    start = manual_effective or date.fromisoformat(effective.value)
    if end and start >= end:
        result.warnings.append(f"生效日期 {start} 不早于失效日期 {end}，请核对")
        if end > date.min:
            effective.value = (end - timedelta(days=1)).isoformat()
            effective.source = "adjusted"
            effective.confidence = "low"
            effective.reason = "日期冲突，建议采用失效日前一天"
    result.requires_confirmation = bool(result.warnings)
