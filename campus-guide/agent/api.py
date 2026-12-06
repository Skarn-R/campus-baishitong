# -*- coding: utf-8 -*-
"""编排层：FastAPI 应用与对外 HTTP 接口。

本模块只定义协议与路由；骨架阶段所有业务接口返回 501，
唯一返回 200 的是运维健康检查。
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from pydantic import BaseModel, Field

from agent.generate import AnswerGenerator
from agent.llm import load_llm_from_env
from agent.router import IntentRouter
from retrieval.embed import LocalHashEmbedder
from retrieval.hybrid import HybridRetriever
from retrieval.rerank import LocalOverlapReranker
from retrieval.service import RetrievalService
from retrieval.store import create_chroma_client, get_or_create_collection
from retrieval.text import split_sentences

app = FastAPI(
    title="校园百事通 API",
    version="0.2.0",
    description="基于 RAG 的校园智能向导 Agent（最小闭环）",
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


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
_LOCK = threading.Lock()
_STATE: dict[str, Any] = {}
_LATENCIES: list[int] = []


def _load_chunks() -> list[dict[str, Any]]:
    path = DATA_DIR / "chunks.jsonl"
    if not path.exists():
        return []
    chunks: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                chunks.append(json.loads(line))
    return chunks


def _load_docs() -> dict[str, Any]:
    path = DATA_DIR / "docs.json"
    if not path.exists():
        return {"docs": [], "chunks": 0, "built_at": None, "errors": []}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _build_state() -> dict[str, Any]:
    chunks = _load_chunks()
    collection = None
    if chunks:
        try:
            client = create_chroma_client(os.environ.get("VECTOR_STORE_DIR", str(DATA_DIR / "chroma")))
            collection = get_or_create_collection(client, "chunks")
        except Exception:  # noqa: BLE001
            collection = None
    retriever = HybridRetriever(
        chunks=chunks,
        embedder=LocalHashEmbedder(),
        collection=collection,
        reranker=LocalOverlapReranker(),
        recall_n=20,
    )
    llm = load_llm_from_env()
    return {
        "chunks": chunks,
        "service": RetrievalService(retriever),
        "router": IntentRouter(llm),
        "generator": AnswerGenerator(llm, ROOT / "prompts" / "system.txt"),
        "llm": llm,
    }


def get_state() -> dict[str, Any]:
    with _LOCK:
        if not _STATE:
            _STATE.update(_build_state())
        return _STATE


def _confidence_reason(level: str) -> str:
    return {
        "high": "材料直接支撑",
        "medium": "材料部分支撑，需要推断",
        "low": "材料支撑不足",
    }.get(level, "材料部分支撑")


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
)
def search(req: SearchRequest) -> SearchResponse:
    """执行向量与 BM25 双路召回、RRF 融合与重排。"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")
    top_k = req.top_k or 5
    filters = req.filters.model_dump() if req.filters else None
    hits = get_state()["service"].search(req.query, top_k=top_k, filters=filters)
    chunks = [
        SearchChunk(
            chunk_id=hit["chunk_id"],
            text=hit["text"],
            doc_title=hit["doc_title"],
            section_path=hit["section_path"],
            page=hit["page"],
            score=hit["score"],
            source_url=hit["source_url"],
        )
        for hit in hits
    ]
    return SearchResponse(chunks=chunks)


# ---------------------------------------------------------------------------
# 问答接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/ask",
    response_model=AskResponse,
    summary="问答主入口",
)
def ask(req: AskRequest) -> AskResponse:
    """完成路由、检索、生成、引用校验与卡片组装。"""
    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="query 不能为空")

    started = time.time()
    state = get_state()
    route = state["router"].route(query)
    route_name = route["route"]

    if route_name == "invalid":
        answer = "这个我不能帮你处理，请换一个校园事务相关的问题。"
        confidence = Confidence(level="low", reason="问题不在允许范围内")
        citations: list[Citation] = []
    elif route_name == "chitchat":
        answer = "你好，我是校园百事通，可以问我报销、校园卡、缓考等校园事务。"
        confidence = Confidence(level="medium", reason="问候或闲聊")
        citations = []
    else:
        hits = state["service"].search(query, top_k=5)
        refuse_threshold = float(os.environ.get("REFUSE_SCORE", "0.15"))
        if not hits or hits[0]["score"] < refuse_threshold:
            answer = "这个我暂时没查到相关规定。建议直接咨询相关部门，或换一个说法再问一次。"
            confidence = Confidence(level="low", reason="知识库中没有足够依据")
            citations = []
        else:
            generation = state["generator"].generate(query, hits)
            answer = generation["answer"]
            level = generation["confidence"]
            citation_texts = {index: hit["text"] for index, hit in enumerate(hits, 1)}
            problems = state["service"].verify(answer, citation_texts)
            if len(problems) > max(1, len(split_sentences(answer)) // 2):
                level = "low"
            confidence = Confidence(level=level, reason=_confidence_reason(level))
            citations = [
                Citation(
                    idx=index,
                    chunk_id=hit["chunk_id"],
                    doc_title=hit["doc_title"],
                    section_path=hit["section_path"],
                    page=hit["page"],
                    snippet=hit["text"][:300],
                    source_url=hit["source_url"],
                )
                for index, hit in enumerate(hits, 1)
            ]

    latency = int((time.time() - started) * 1000)
    _LATENCIES.append(latency)
    del _LATENCIES[:-200]
    return AskResponse(
        msg_id=f"m_{uuid.uuid4().hex[:12]}",
        route=route_name,  # type: ignore[arg-type]
        answer=answer,
        citations=citations,
        checklist=[],
        confidence=confidence,
        followups=[],
        latency_ms=latency,
    )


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
)
def stats() -> StatsResponse:
    """返回知识库与运行状态。"""
    state = get_state()
    meta = _load_docs()
    recent = _LATENCIES[-50:]
    llm = state["llm"]
    return StatsResponse(
        docs=len(meta.get("docs", [])),
        chunks=len(state["chunks"]),
        built_at=meta.get("built_at"),
        llm=llm is not None,
        model=os.environ.get("LLM_MODEL", "deepseek-chat") if llm is not None else None,
        avg_latency_ms=int(sum(recent) / len(recent)) if recent else None,
    )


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
)
def docs() -> DocsResponse:
    """返回知识库文档清单。"""
    meta = _load_docs()
    doc_infos = [
        DocInfo(
            doc_id=doc.get("doc_id", ""),
            title=doc.get("title", ""),
            file=doc.get("file", ""),
            dept=doc.get("dept"),
            pages=doc.get("pages"),
            chunks=int(doc.get("chunks", 0)),
            effective_date=doc.get("effective_date"),
            status=doc.get("status", "有效"),
        )
        for doc in meta.get("docs", [])
    ]
    return DocsResponse(
        docs=doc_infos,
        chunks=int(meta.get("chunks", 0)),
        built_at=meta.get("built_at"),
        errors=meta.get("errors", []),
    )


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
