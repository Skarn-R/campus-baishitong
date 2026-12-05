# -*- coding: utf-8 -*-
"""编排层：FastAPI 应用与对外 HTTP 接口。

本模块只定义协议与路由；骨架阶段所有业务接口返回 501，
唯一返回 200 的是运维健康检查。
"""
from __future__ import annotations

from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

app = FastAPI(
    title="校园百事通 API",
    version="0.1.0",
    description="基于 RAG 的校园智能向导 Agent（骨架）",
)

NOT_IMPLEMENTED = {501: {"description": "骨架阶段尚未实现"}}


# ---------------------------------------------------------------------------
# 通用响应模型
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    """健康检查响应。"""

    status: Literal["ok"] = "ok"
    version: str


class Citation(BaseModel):
    """回答中的一条出处。"""

    idx: int
    chunk_id: str
    doc_title: str
    section_path: str
    page: int | None = None
    snippet: str
    source_url: str | None = None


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
# 检索接口模型
# ---------------------------------------------------------------------------
class SearchFilters(BaseModel):
    """检索过滤条件。"""

    role: str | None = None
    dept: str | None = None
    audience: str | None = None


class SearchRequest(BaseModel):
    """检索请求。"""

    query: str
    top_k: int | None = Field(default=None, gt=0)
    filters: SearchFilters | None = None


class SearchChunk(BaseModel):
    """检索命中的知识块。"""

    chunk_id: str
    text: str
    doc_title: str
    section_path: str
    page: int | None = None
    score: float
    source_url: str | None = None


class SearchResponse(BaseModel):
    """检索响应。"""

    chunks: list[SearchChunk] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 问答接口模型
# ---------------------------------------------------------------------------
class AskUser(BaseModel):
    """提问者身份。"""

    role: str | None = None
    college: str | None = None


class AskRequest(BaseModel):
    """问答请求。"""

    query: str
    session_id: str | None = None
    user: AskUser | None = None
    stream: bool = False


class AskResponse(BaseModel):
    """问答响应。"""

    msg_id: str
    route: Literal["qa", "procedure", "chitchat", "invalid"]
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    checklist: list[ChecklistItem] = Field(default_factory=list)
    confidence: Confidence
    followups: list[str] = Field(default_factory=list)
    latency_ms: int


# ---------------------------------------------------------------------------
# 工具、反馈、统计模型
# ---------------------------------------------------------------------------
class ToolResponse(BaseModel):
    """工具调用响应。"""

    name: str
    data: dict[str, Any]
    summary: str


class FeedbackRequest(BaseModel):
    """用户反馈请求。"""

    msg_id: str
    rating: Literal["up", "down"]
    comment: str | None = None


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
# 知识库管理模型
# ---------------------------------------------------------------------------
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


class DocsResponse(BaseModel):
    """文档列表响应。"""

    docs: list[DocInfo] = Field(default_factory=list)
    chunks: int
    built_at: str | None = None
    errors: list[dict[str, Any]] = Field(default_factory=list)


class UploadResponse(BaseModel):
    """上传响应。"""

    ok: bool = True
    task_id: str


class IngestRequest(BaseModel):
    """入库请求。"""

    mode: Literal["full", "incremental"] = "full"
    dry_run: bool = False


class IngestResponse(BaseModel):
    """入库响应。"""

    ok: bool = True
    docs: int
    chunks: int


class LoginRequest(BaseModel):
    """管理员登录请求。"""

    password: str


class LoginResponse(BaseModel):
    """管理员登录响应。"""

    token: str
    expires_in: int


# ---------------------------------------------------------------------------
# 依赖与辅助
# ---------------------------------------------------------------------------
def require_admin(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    """校验管理员令牌。

    Args:
        x_admin_token: 请求头 X-Admin-Token。

    Returns:
        无。

    Raises:
        HTTPException: 501，管理员认证尚未实现。
    """
    # TODO(待确认): 认证方式见 TODO.md 第 9 项
    raise HTTPException(status_code=501, detail="管理员认证尚未实现")


def _not_implemented(feature: str) -> HTTPException:
    """构造统一的未实现异常。

    Args:
        feature: 能力名称。

    Returns:
        状态码 501 的 HTTPException。
    """
    return HTTPException(status_code=501, detail=f"{feature}尚未实现")


# ---------------------------------------------------------------------------
# 运维接口
# ---------------------------------------------------------------------------
@app.get(
    "/api/health",
    response_model=HealthResponse,
    summary="健康检查",
)
def health() -> HealthResponse:
    """返回服务存活状态。

    Returns:
        服务状态与版本号。

    Raises:
        无。
    """
    return HealthResponse(status="ok", version=app.version)


# ---------------------------------------------------------------------------
# 检索接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/search",
    response_model=SearchResponse,
    summary="混合检索",
    responses=NOT_IMPLEMENTED,
)
def search(req: SearchRequest) -> SearchResponse:
    """执行向量与 BM25 双路召回、RRF 融合与重排。

    Args:
        req: 查询文本、返回条数与过滤条件。

    Returns:
        候选知识块列表，每块带页码与章节等溯源字段。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("混合检索")


# ---------------------------------------------------------------------------
# 问答接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/ask",
    response_model=AskResponse,
    summary="问答主入口",
    responses=NOT_IMPLEMENTED,
)
def ask(req: AskRequest) -> AskResponse:
    """完成路由、检索、生成、引用校验与卡片组装。

    Args:
        req: 问题、会话标识、提问者身份与流式开关。

    Returns:
        结构化回答，包含出处、清单、置信度与追问建议。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("问答主流程")


# ---------------------------------------------------------------------------
# 工具接口
# ---------------------------------------------------------------------------
@app.get(
    "/api/tools/{name}",
    response_model=ToolResponse,
    summary="工具调用",
    responses=NOT_IMPLEMENTED,
)
def call_tool(
    name: str,
    city: str | None = None,
    keyword: str | None = None,
    month: str | None = None,
    dept: str | None = None,
    building: str | None = None,
) -> ToolResponse:
    """按工具名执行查询。

    Args:
        name: 工具名，如 weather、calendar、contact、classroom。
        city: 天气工具使用的城市名。
        keyword: 校历工具使用的节点关键词。
        month: 校历工具使用的月份。
        dept: 电话工具使用的部门名。
        building: 空教室工具使用的楼栋名。

    Returns:
        工具结构化结果与一句话摘要。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("工具调用")


# ---------------------------------------------------------------------------
# 反馈接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/feedback",
    response_model=FeedbackResponse,
    summary="用户反馈",
    responses=NOT_IMPLEMENTED,
)
def feedback(req: FeedbackRequest) -> FeedbackResponse:
    """记录用户对回答的评价。

    Args:
        req: 消息 ID、赞踩与可选评论。

    Returns:
        记录结果。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("用户反馈")


# ---------------------------------------------------------------------------
# 统计接口
# ---------------------------------------------------------------------------
@app.get(
    "/api/stats",
    response_model=StatsResponse,
    summary="运行状态",
    responses=NOT_IMPLEMENTED,
)
def stats() -> StatsResponse:
    """返回知识库与运行状态。

    Returns:
        文档数、块数、构建时间、模型状态与平均延迟。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("运行状态")


# ---------------------------------------------------------------------------
# 知识库管理接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/upload",
    response_model=UploadResponse,
    summary="上传文档",
    responses=NOT_IMPLEMENTED,
    dependencies=[Depends(require_admin)],
)
def upload(
    file: UploadFile = File(...),
    dept: str | None = None,
    effective_date: str | None = None,
) -> UploadResponse:
    """保存上传文件并创建入库任务。

    Args:
        file: 上传的原始文件。
        dept: 发布部门。
        effective_date: 生效日期。

    Returns:
        入库任务标识。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("文档上传")


@app.post(
    "/api/ingest",
    response_model=IngestResponse,
    summary="重新入库",
    responses=NOT_IMPLEMENTED,
    dependencies=[Depends(require_admin)],
)
def ingest(req: IngestRequest) -> IngestResponse:
    """扫描原始目录并重建知识库。

    Args:
        req: 入库模式与是否试跑。

    Returns:
        入库后的文档数与块数。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("知识库入库")


@app.get(
    "/api/docs",
    response_model=DocsResponse,
    summary="文档列表",
    responses=NOT_IMPLEMENTED,
)
def docs() -> DocsResponse:
    """返回知识库文档清单。

    Returns:
        文档列表、块数、构建时间与解析错误。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("文档列表")


# ---------------------------------------------------------------------------
# 管理端登录
# ---------------------------------------------------------------------------
@app.post(
    "/api/admin/login",
    response_model=LoginResponse,
    summary="管理员登录",
    responses=NOT_IMPLEMENTED,
)
def admin_login(req: LoginRequest) -> LoginResponse:
    """用管理端口令换取访问令牌。

    Args:
        req: 管理员口令。

    Returns:
        令牌与有效期。

    Raises:
        HTTPException: 501，尚未实现。
    """
    raise _not_implemented("管理员登录")
