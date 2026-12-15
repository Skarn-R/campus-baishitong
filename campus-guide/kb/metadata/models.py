"""提取依据与管理员选用的元数据分开保存。"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["extracted", "derived", "publication", "default", "adjusted", "manual", "missing", "filename"]
Confidence = Literal["high", "medium", "low", "missing"]
FieldName = Literal["title", "department", "effective_date", "expiration_date"]
FIELDS: tuple[FieldName, ...] = ("title", "department", "effective_date", "expiration_date")


class Candidate(BaseModel):
    value: str | None
    confidence: Confidence
    text: str
    block_index: int | None = None
    page: int | None = None
    reason: str = ""


class Suggestion(BaseModel):
    value: str | None = None
    source: Source = "missing"
    confidence: Confidence = "missing"
    candidates: list[Candidate] = Field(default_factory=list)
    reason: str = ""


class Extraction(BaseModel):
    title: Suggestion = Field(default_factory=Suggestion)
    department: Suggestion
    publish_date: Suggestion = Field(default_factory=Suggestion)
    effective_date: Suggestion
    expiration_date: Suggestion
    requires_confirmation: bool = False
    warnings: list[str] = Field(default_factory=list)


class MetadataSources(BaseModel):
    sources: dict[FieldName, Source] = Field(default_factory=dict)
    processing_id: str | None = None
    confirmed_processing: str | None = None


class Validation(BaseModel):
    is_expired: bool
    can_publish: bool
    can_publish_after_confirmation: bool
    requires_confirmation: bool
    issues: list[str]


def date_issues(effective: date | None, expiration: date | None, today: date) -> list[str]:
    """生效日包含当天，失效日从北京时间零点起停止使用。"""
    issues = []
    if effective and expiration and expiration <= effective:
        issues.append("失效日期须晚于生效日期")
    if expiration and expiration <= today:
        issues.append("文档已过期，无法发布")
    return issues
