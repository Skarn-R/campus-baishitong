# -*- coding: utf-8 -*-
"""接口契约模型：全部 Pydantic 请求/响应模型集中定义。

`agent/api/__init__.py` 与各 router 都从这里取模型，因此这里是接口字段的唯一来源；
改动任何字段都必须同步 `docs/api.md`。
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator
from agent.sop.models import MatterConfig


CampusSection = Literal["quick", "life"]
CampusId = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]


class _CampusModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CampusItem(_CampusModel):
    id: CampusId
    title: str = Field(min_length=1, max_length=100)
    location: str = Field(max_length=200)
    content: str = Field(min_length=1, max_length=5000)
    is_sample: StrictBool


class CampusCategory(_CampusModel):
    id: CampusId
    name: str = Field(min_length=1, max_length=50)
    description: str = Field(max_length=300)
    items: list[CampusItem] = Field(max_length=100)


class CampusContent(_CampusModel):
    revision: str = Field(min_length=1, max_length=128)
    categories: list[CampusCategory] = Field(max_length=50)

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({c.id for c in self.categories}) != len(self.categories):
            raise ValueError("栏目内分类 ID 不可重复")
        ids = [item.id for c in self.categories for item in c.items]
        if len(set(ids)) != len(ids):
            raise ValueError("栏目内条目 ID 不可重复")
        return self

# ---------------------------------------------------------------------------
# 通用
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    """健康检查响应。"""

    status: Literal["ok"] = "ok"
    version: str


class Citation(BaseModel):
    """回答中的一条出处。"""

    idx: int
    chunk_id: str
    doc_id: str = ""
    doc_title: str
    section_path: str
    page: int | None = None
    snippet: str
    source_url: str | None = None
    page_end: int | None = None
    article_number: str | None = None
    version_label: str | None = None
    effective_date: str | None = None
    source_status: str | None = None


class HistoricalCitation(BaseModel):
    chunk_id: str
    doc_id: str
    source_status: str
    doc_title: str | None = None
    section_path: str | None = None
    page: int | None = None
    page_end: int | None = None
    article_number: str | None = None
    snippet: str | None = None


class CitationProblemOut(BaseModel):
    """引用校验发现的一条问题。"""

    sentence: str
    reason: str


class ChecklistItem(BaseModel):
    """材料清单中的一项。"""

    item: str
    where: str
    done: bool = False


class Confidence(BaseModel):
    """答案置信度。"""

    level: Literal["high", "medium", "low"]
    score: float | None = None
    reason: str


# ---------------------------------------------------------------------------
# 检索
# ---------------------------------------------------------------------------
class SearchFilters(BaseModel):
    """检索过滤条件。"""

    role: str | None = None
    dept: str | None = None
    audience: str | None = None


class SearchRequest(BaseModel):
    """检索请求。"""

    query: str = Field(max_length=500)
    top_k: int | None = Field(default=None, gt=0, le=20)
    filters: SearchFilters | None = None


class SearchChunk(BaseModel):
    """检索命中的知识块。"""

    chunk_id: str
    doc_id: str = ""
    text: str
    doc_title: str
    section_path: str
    page: int | None = None
    score: float
    source_url: str | None = None
    page_end: int | None = None
    article_number: str | None = None
    version_label: str | None = None
    effective_date: str | None = None


class SearchResponse(BaseModel):
    """检索响应。"""

    chunks: list[SearchChunk] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 问答
# ---------------------------------------------------------------------------
class AskUser(BaseModel):
    """提问者身份。"""

    role: str | None = None
    college: str | None = None


class RecentTurn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    topic: str = Field(max_length=320)


class ConversationContext(BaseModel):
    active_topic: str = Field(default="", max_length=320)
    active_matter_id: str | None = Field(default=None, max_length=64)
    clarification_count: int = Field(default=0, ge=0, le=2)
    pending_field: str | None = Field(default=None, max_length=60)
    recent_turns: list[RecentTurn] = Field(default_factory=list, max_length=6)


class EvidenceRow(BaseModel):
    name: str
    hours: str | None = None
    location: str | None = None
    citation: int

    def as_text(self) -> str:
        values = [v or "未列明" for v in (self.name, self.hours, self.location) if v is not None]
        return " · ".join(values) + f"[{self.citation}]"


class AnswerSection(BaseModel):
    answer_type: str = "text"
    summary: str = ""
    items: list[EvidenceRow] = Field(default_factory=list)
    task_id: str
    topic: str
    status: Literal["answered", "partial", "refused", "clarify", "conflict", "interrupted"]
    answer: str
    pending_field: str | None = None
    clarification_count: int = 0
    clarification: str = ""
    conditions: list[str] = Field(default_factory=list)
    time_notice: str = ""
    citation_indices: list[int] = Field(default_factory=list)
    matter_id: str | None = None
    guide_available: bool = False
    followups: list[str] = Field(default_factory=list)


class AskRequest(BaseModel):
    """问答请求。"""

    profile: Literal["smart", "legacy"] = "legacy"
    context: ConversationContext | None = None
    progress: bool = False
    structured: bool = False
    stream_mode: Literal["section", "sentence"] = "section"
    query: str = Field(max_length=500)
    session_id: str | None = None
    user: AskUser | None = None
    stream: bool = False
    ablation: Literal[
        "vector_only",
        "bm25_only",
        "no_rrf",
        "no_rerank",
        "no_cite",
        "no_retrieval",
    ] | None = None

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        if self.profile == "smart" and self.ablation:
            raise ValueError("智能问答与旧版消融评测不能同时使用")
        return self


class GuideAsk(AskRequest):
    """只由后端根据向导会话生成。"""
    goal: str
    keywords: list[str]
    conditions: dict[str, str]


class GuideGenerate(BaseModel):
    generation_id: str


class AskCancelRequest(BaseModel):
    token: str = Field(min_length=32, max_length=96)


class AskCancelResponse(BaseModel):
    status: Literal["cancelling", "finished"]


class AskResponse(BaseModel):
    """问答响应。"""

    msg_id: str
    route: Literal["qa", "procedure", "chitchat", "invalid"]
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    checklist: list[ChecklistItem] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    matter: dict[str, Any] | None = None
    confidence: Confidence
    followups: list[str] = Field(default_factory=list)
    problems: list[CitationProblemOut] = Field(default_factory=list)
    latency_ms: int
    generation_source: Literal["none", "llm", "extractive", "direct"] = "none"
    profile: Literal["legacy", "smart"] = "legacy"
    result_status: Literal["answered", "partial", "clarify", "refused", "unavailable", "interrupted"] | None = None
    planner_source: Literal["rule", "llm", "none"] = "none"
    sections: list[AnswerSection] = Field(default_factory=list)
    retrieval_rounds: int = 0
    model_calls: int = 0
    model_attempts: int | None = None
    ablation: str | None = None
    timings_ms: dict[str, int] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 工具、反馈、统计
# ---------------------------------------------------------------------------
class ToolResponse(BaseModel):
    """工具调用响应。"""

    name: str
    data: dict[str, Any]
    summary: str


class FeedbackRequest(BaseModel):
    """用户反馈请求。"""

    msg_id: str = Field(min_length=1, max_length=80)
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackResponse(BaseModel):
    """用户反馈响应。"""

    ok: bool = True


class StatsResponse(BaseModel):
    """运行状态响应。"""

    docs: int
    chunks: int
    built_at: str | None = None
    llm: bool
    model: str | None = None
    avg_latency_ms: int | None = None


# ---------------------------------------------------------------------------
# 知识库管理
# ---------------------------------------------------------------------------
class Publication(BaseModel):
    processing_id: str = Field(min_length=1, max_length=128)
    revision: int = Field(ge=1)
    replaces: str | None = None
    confirm_metadata: StrictBool = False


class DocumentEdit(BaseModel):
    revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    department: str | None = Field(default=None, max_length=120)
    effective_date: date | None = None
    expiration_date: date | None = None
    source_url: str | None = None
    audience: list[str] = Field(default_factory=list)
    version_label: str | None = Field(default=None, max_length=100)
    confirm_processing: str | None = Field(default=None, min_length=1, max_length=128)


class RechunkRequest(BaseModel):
    processing_id: str = Field(min_length=1, max_length=128)


class JobReceipt(BaseModel):
    task_id: str


class UploadReceipt(JobReceipt):
    version_id: str
    duplicate: bool


class DocInfo(BaseModel):
    """知识库中的一份文档。"""

    doc_id: str
    title: str
    file: str
    dept: str | None = None
    pages: int | None = None
    chunks: int
    effective_date: str | None = None
    status: str | None = None
    original_file: str | None = None
    audience: list[str] = Field(default_factory=list)
    superseded_by: str | None = None
    uploaded_at: str | None = None


class DocsResponse(BaseModel):
    """文档列表响应。"""

    docs: list[DocInfo] = Field(default_factory=list)
    chunks: int
    built_at: str | None = None
    errors: list[dict[str, Any]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 通知
# ---------------------------------------------------------------------------
class NoticeInfo(BaseModel):
    """一条通知。"""

    notice_id: str
    title: str
    content: str
    dept: str | None = None
    category: str
    pinned: bool = False
    publish_at: str
    expires_at: str | None = None
    doc_id: str | None = None
    doc_title: str | None = None
    link: str | None = None
    source: Literal["手动", "自动"] = "手动"
    state: Literal["上线", "已下线", "已过期"] = "上线"


class NoticeListResponse(BaseModel):
    """通知列表响应。"""

    notices: list[NoticeInfo] = Field(default_factory=list)


class NoticeCreateRequest(BaseModel):
    """发布通知请求。"""

    title: str
    content: str
    dept: str | None = None
    category: str = "其他"
    pinned: bool = False
    expires_at: str | None = None
    doc_id: str | None = None
    link: str | None = None


class NoticeUpdateRequest(BaseModel):
    """编辑通知请求；只传需要修改的字段。"""

    title: str | None = None
    content: str | None = None
    dept: str | None = None
    category: str | None = None
    pinned: bool | None = None
    expires_at: str | None = None
    doc_id: str | None = None
    link: str | None = None
    status: Literal["上线", "已下线"] | None = None


class NoticeDeleteResponse(BaseModel):
    """删除通知响应。"""

    ok: bool = True
    notice_id: str


# ---------------------------------------------------------------------------
# 办事向导
# ---------------------------------------------------------------------------
class MatterListResponse(BaseModel):
    """办事事项列表。"""

    matters: list[dict[str, Any]] = Field(default_factory=list)


class BatchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = None
    query: str = Field(default="", max_length=300)


class BatchSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["selected", "filtered"]
    request_id: CampusId
    version_ids: list[CampusId] = Field(default_factory=list)
    excluded_ids: list[CampusId] = Field(default_factory=list)
    filters: BatchFilters | None = None

    @model_validator(mode="after")
    def check_mode(self) -> Self:
        if self.mode == "selected":
            if not self.version_ids or self.filters or self.excluded_ids:
                raise ValueError("请选择文档，手动选择不可混用筛选模式")
        elif self.filters is None or self.version_ids:
            raise ValueError("请指定筛选范围")
        return self


class BatchConfirmation(BaseModel):
    confirm: StrictBool


class MatterRevision(BaseModel):
    revision: int = Field(ge=1)


class MatterUpdate(MatterRevision):
    config: MatterConfig


class SOPStartRequest(BaseModel):
    """开始办事向导请求。"""

    matter_id: str
    session_id: str | None = None


class SOPStepRequest(BaseModel):
    """提交槽位回答请求。"""

    session_id: str
    value: str | list[str] = ""
    step_id: str | None = None
    action: Literal["answer", "back", "restart", "cancel", "regenerate"] = "answer"
    revision: int = Field(ge=0)


class SOPResponse(BaseModel):
    """办事向导回合响应。"""

    session_id: str
    matter_id: str
    matter_name: str
    session_token: str | None = None
    current_step: dict[str, Any] | None = None
    labels: dict[str, str] = Field(default_factory=dict)
    revision: int = 0
    generation_id: str | None = None
    ask: str | None = None
    current_slot: str | None = None
    missing_slots: list[str] = Field(default_factory=list)
    checklist: list[dict[str, Any]] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    office: str = ""
    deadline: str = ""
    done: bool = False
    status: str = "active"
    slots: dict[str, str] = Field(default_factory=dict)
    draft_notice: str = ""
    message: str = ""


# ---------------------------------------------------------------------------
# 评测汇总
# ---------------------------------------------------------------------------
class EvalModeMetric(BaseModel):
    """某个评测模式的汇总指标。"""

    mode: str
    label: str
    questions: int
    answered: int
    answer_questions: int = 0
    refuse_questions: int = 0
    cite_hit_rate: float
    answer_correct_rate: float
    refuse_correct_rate: float
    citation_pass_rate: float | None
    avg_latency_ms: int
    p50_latency_ms: int
    p95_latency_ms: int = 0
    request_errors: int = 0
    degraded_answers: int = 0


class EvalSummaryResponse(BaseModel):
    """评测汇总；本地没有运行结果时 available 为 False。"""

    available: bool
    run_id: str | None = None
    """本次展示的批次目录名，如 20261213_012219；旧版扁平结果为空。"""
    available_runs: list[str] = Field(default_factory=list)
    """本地可选的批次，按时间倒序。"""
    generated_at: str | None = None
    total_questions: int = 0
    run_meta: dict[str, Any] = Field(default_factory=dict)
    compare_rag: list[EvalModeMetric] = Field(default_factory=list)
    compare_recall: list[EvalModeMetric] = Field(default_factory=list)
    ablation: list[EvalModeMetric] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 日志管理
# ---------------------------------------------------------------------------
class LogFileInfo(BaseModel):
    """一个按日切分的日志文件。"""

    name: str
    date: str
    size_bytes: int
    lines: int


class LogListResponse(BaseModel):
    """日志文件列表与目录概况。"""

    directory: str
    retention_days: int
    total_size_bytes: int
    file_count: int
    files: list[LogFileInfo] = Field(default_factory=list)


class LogEntry(BaseModel):
    """一条日志。"""

    ts: str
    level: str
    event: str
    fields: dict[str, Any] = Field(default_factory=dict)


class LogContentResponse(BaseModel):
    """日志内容。"""

    name: str
    scanned: int
    returned: int
    entries: list[LogEntry] = Field(default_factory=list)


class LogDeleteResponse(BaseModel):
    """删除日志响应。"""

    ok: bool = True
    name: str | None = None
    deleted: int = 0


# ---------------------------------------------------------------------------
# 管理端安全
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    """管理员登录请求。"""

    password: str


class LoginResponse(BaseModel):
    """管理员登录响应。"""

    token: str
    expires_in: int


class LogoutResponse(BaseModel):
    """登出响应。"""

    ok: bool = True
