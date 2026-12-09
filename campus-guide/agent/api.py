# -*- coding: utf-8 -*-
"""编排层：FastAPI 应用与对外 HTTP 接口。

本模块只定义协议与路由；骨架阶段所有业务接口返回 501，
唯一返回 200 的是运维健康检查。
"""
from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import config
from agent.feedback import save_feedback
from agent.generate import AnswerGenerator, cited_indices
from agent.llm import load_llm_from_env
from agent.logging_setup import (
    clear_log_files,
    delete_log_file,
    list_log_files,
    log_dir,
    read_log_file,
    setup_logging,
    storage_info,
)
from agent.router import IntentRouter
from agent.session import SessionState, session_store
from agent.sop.engine import SOPEngine
from agent.tools import call_tool
from kb import manage
from kb import notices as notices_store
from kb.build_all import build_knowledge_base
from retrieval.embed import create_embedder
from retrieval.hybrid import HybridRetriever
from retrieval.rerank import LocalOverlapReranker
from retrieval.service import RetrievalService
from retrieval.store import create_chroma_client, get_or_create_collection
from retrieval.text import split_sentences

logger = setup_logging()


def _log_event(level: int, event: str, **fields: Any) -> None:
    """输出一行结构化日志；不包含用户问题原文与个人信息。"""
    payload = {"event": event, **fields}
    logger.log(level, json.dumps(payload, ensure_ascii=False))


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """服务启动后在后台预热索引，避免第一次提问时才加载 Chroma 与 BM25。"""
    threading.Thread(target=get_state, name="warm-up", daemon=True).start()
    yield


app = FastAPI(
    lifespan=_lifespan,
    title="校园百事通 API",
    version="0.2.0",
    description="基于 RAG 的校园智能向导 Agent（最小闭环）",
)



_LOG_SKIP_PREFIXES = ("/api/admin/logs",)
"""日志管理接口自身的访问不写日志，避免“删日志的日志”反复重建文件。"""


@app.middleware("http")
async def _access_log(request: Request, call_next: Any) -> Any:
    """记录结构化访问日志：方法、路径、状态码、耗时；不记录问题原文与 IP。"""
    request_id = uuid.uuid4().hex[:8]
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = int((time.perf_counter() - started) * 1000)
        _log_event(
            logging.ERROR,
            "request_failed",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            latency_ms=elapsed,
        )
        raise
    elapsed = int((time.perf_counter() - started) * 1000)
    if not request.url.path.startswith(_LOG_SKIP_PREFIXES):
        _log_event(
            logging.INFO,
            "request",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            latency_ms=elapsed,
        )
    response.headers["X-Request-Id"] = request_id
    return response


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
    doc_id: str = ""
    doc_title: str
    section_path: str
    page: int | None = None
    snippet: str
    source_url: str | None = None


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
# 检索接口模型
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


ABLATION_MODES = (
    "vector_only",
    "bm25_only",
    "no_rrf",
    "no_rerank",
    "no_cite",
    "no_retrieval",
)
"""评测用消融模式；None 表示完整系统。"""


class AskRequest(BaseModel):
    """问答请求。"""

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
    ablation: str | None = None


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


class TaskInfo(BaseModel):
    """入库任务信息。"""

    task_id: str
    status: str
    progress: int = 0
    file: str
    title: str | None = None
    message: str | None = None
    created_at: str
    finished_at: str | None = None


class TaskListResponse(BaseModel):
    """入库任务列表。"""

    tasks: list[TaskInfo] = Field(default_factory=list)


class DocChunk(BaseModel):
    """文档切块预览。"""

    chunk_id: str
    page: int | None = None
    section_path: str = ""
    text: str
    status: str = "有效"


class DocChunksResponse(BaseModel):
    """文档切块列表。"""

    doc_id: str
    chunks: list[DocChunk] = Field(default_factory=list)


class DisableResponse(BaseModel):
    """禁用文档响应。"""

    ok: bool = True
    doc_id: str


class LogoutResponse(BaseModel):
    """登出响应。"""

    ok: bool = True


# ---------------------------------------------------------------------------
# 通知模型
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


class MatterListResponse(BaseModel):
    """办事事项列表。"""

    matters: list[dict[str, Any]] = Field(default_factory=list)


class SOPStartRequest(BaseModel):
    """开始办事向导请求。"""

    matter_id: str
    session_id: str | None = None


class SOPStepRequest(BaseModel):
    """提交槽位回答请求。"""

    session_id: str
    value: str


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
    citation_pass_rate: float
    avg_latency_ms: int
    p50_latency_ms: int


class EvalSummaryResponse(BaseModel):
    """评测汇总；本地没有运行结果时 available 为 False。"""

    available: bool
    generated_at: str | None = None
    total_questions: int = 0
    run_meta: dict[str, Any] = Field(default_factory=dict)
    compare_rag: list[EvalModeMetric] = Field(default_factory=list)
    compare_recall: list[EvalModeMetric] = Field(default_factory=list)
    ablation: list[EvalModeMetric] = Field(default_factory=list)


class SOPResponse(BaseModel):
    """办事向导回合响应。"""

    session_id: str
    matter_id: str
    matter_name: str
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
    draft_notice: str
    message: str = ""


# ---------------------------------------------------------------------------
# 日志模型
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
# 依赖与辅助
# ---------------------------------------------------------------------------
_TOKEN_LOCK = threading.Lock()
_TOKENS: dict[str, float] = {}


def _token_ttl() -> int:
    return config.admin_token_ttl_seconds()


def _issue_token() -> tuple[str, int]:
    ttl = max(60, _token_ttl())
    token = secrets.token_urlsafe(32)
    now = time.time()
    with _TOKEN_LOCK:
        for key, expiry in list(_TOKENS.items()):
            if expiry < now:
                _TOKENS.pop(key, None)
        _TOKENS[token] = now + ttl
    return token, ttl


def require_admin(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    """校验管理员令牌。

    Args:
        x_admin_token: 请求头 X-Admin-Token。

    Raises:
        HTTPException: 503 未配置口令；401 缺少或无效令牌。
    """
    password = config.admin_password()
    if not password:
        raise HTTPException(status_code=503, detail="未配置 ADMIN_PASSWORD")
    if not x_admin_token:
        raise HTTPException(status_code=401, detail="缺少 X-Admin-Token")
    now = time.time()
    with _TOKEN_LOCK:
        expiry = _TOKENS.get(x_admin_token)
        if not expiry or expiry < now:
            _TOKENS.pop(x_admin_token, None)
            raise HTTPException(status_code=401, detail="令牌无效或已过期")


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
MATTERS_DIR = Path(__file__).resolve().parent / "sop" / "matters"
SOP_ENGINE = SOPEngine(MATTERS_DIR)
_LOCK = threading.Lock()
_STATE: dict[str, Any] = {}
_LATENCIES: list[int] = []


def _load_chunks() -> list[dict[str, Any]]:
    path = config.chunks_path()
    if not path.is_absolute():
        path = ROOT / path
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
            vector_dir = config.vector_store_dir()
            if not vector_dir.is_absolute():
                vector_dir = ROOT / vector_dir
            client = create_chroma_client(vector_dir)
            collection = get_or_create_collection(client, "chunks")
        except Exception:  # noqa: BLE001
            collection = None
            _log_event(logging.WARNING, "vector_store_unavailable", fallback="bm25_only")
    retriever = HybridRetriever(
        chunks=chunks,
        embedder=create_embedder(config.embedding_provider(), config.embedding_model()),
        collection=collection,
        reranker=LocalOverlapReranker(),
        recall_n=config.recall_n(),
        rrf_k=config.rrf_k(),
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


_TASKS: dict[str, dict[str, Any]] = {}
_TASK_LOCK = threading.Lock()


def _create_task(file_name: str, title: str | None) -> str:
    task_id = f"t_{uuid.uuid4().hex[:12]}"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _TASK_LOCK:
        _TASKS[task_id] = {
            "task_id": task_id,
            "status": "排队中",
            "progress": 0,
            "file": file_name,
            "title": title,
            "message": None,
            "created_at": now,
            "finished_at": None,
        }
    return task_id


def _update_task(task_id: str, **fields: Any) -> None:
    with _TASK_LOCK:
        task = _TASKS.get(task_id)
        if task:
            task.update(fields)


def _task_list() -> list[dict[str, Any]]:
    with _TASK_LOCK:
        return [
            dict(task)
            for task in sorted(_TASKS.values(), key=lambda item: item["created_at"], reverse=True)
        ]


def _reload_state() -> None:
    new_state = _build_state()   # 先在锁外构建，失败不影响在途请求
    with _LOCK:
        _STATE.clear()
        _STATE.update(new_state)


def _run_ingest_task(task_id: str, path: Path, meta: dict[str, Any]) -> None:
    _update_task(task_id, status="解析中", progress=10)
    try:
        result = manage.ingest_document(path, meta)
        message = f"新增 {result['chunks']} 块"
        if result["superseded"]:
            message += f"，替代 {len(result['superseded'])} 个旧版本"
        _update_task(
            task_id,
            status="已完成",
            progress=100,
            message=message,
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        _reload_state()
    except Exception as exc:  # noqa: BLE001
        _update_task(
            task_id,
            status="失败",
            message=str(exc),
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )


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
            doc_id=hit.get("doc_id", ""),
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
_INVALID_ANSWER = "这个我不能帮你处理，请换一个校园事务相关的问题。"
_CHITCHAT_ANSWER = "你好，我是校园百事通，可以问我报销、校园卡、缓考等校园事务。"
_REFUSE_ANSWER = "这个我暂时没查到相关规定。建议直接咨询相关部门，或换一个说法再问一次。"
_CLARIFY_ANSWER = "这个问题我查到的资料不太够，可能换个说法能查到更准的结果。你可以参考下面的建议再问一次。"


_RETRIEVAL_MODES = {
    "vector_only": "vector_only",
    "bm25_only": "bm25_only",
    "no_rrf": "no_rrf",
    "no_rerank": "no_rerank",
}


def _build_citations(hits: list[Any]) -> list[Citation]:
    return [
        Citation(
            idx=index,
            chunk_id=hit["chunk_id"],
            doc_id=hit.get("doc_id", ""),
            doc_title=hit["doc_title"],
            section_path=hit["section_path"],
            page=hit["page"],
            snippet=hit["text"][:300],
            source_url=hit["source_url"],
        )
        for index, hit in enumerate(hits, 1)
    ]


def _plan_ask(
    query: str,
    ablation: str | None = None,
) -> tuple[str, list[Any], tuple[str, Confidence] | None, dict[str, Any]]:
    """路由并检索；不需要生成时直接给出答案。

    Args:
        query: 用户问题。
        ablation: 评测用消融模式，见 ABLATION_MODES。

    Returns:
        (路由名, 命中的知识块, 提前给出的 (答案, 置信度), 结构化附加字段)。
        结构化附加字段含 matter/steps/checklist/followups，需要生成时 early 为 None。
    """
    state = get_state()
    route_name = state["router"].route(query)["route"]
    extras: dict[str, Any] = {}
    if route_name == "invalid":
        return route_name, [], (_INVALID_ANSWER, Confidence(level="low", reason="问题不在允许范围内")), extras
    if route_name == "chitchat":
        return route_name, [], (_CHITCHAT_ANSWER, Confidence(level="medium", reason="问候或闲聊")), extras
    # procedure 路由：接通办事向导，把步骤/清单回填结构化卡片
    if route_name == "procedure":
        matter = SOP_ENGINE.find(query)
        if matter:
            extras["matter"] = {"id": matter["id"], "name": matter["name"], "office": matter["office"]}
            extras["steps"] = matter["steps"]
            extras["checklist"] = [
                {"item": m["item"], "where": m["where"], "done": False}
                for m in matter["materials"]
            ]
    if ablation == "no_retrieval":
        # 无检索直答对照组：不查知识库，直接让模型凭通用知识回答
        return route_name, [], None, extras
    hits = state["service"].search(
        query,
        top_k=config.top_k(),
        mode=_RETRIEVAL_MODES.get(ablation or ""),
    )
    top_score = max((h["score"] for h in hits), default=0.0)
    if not hits or top_score < config.refuse_score():
        _log_event(
            logging.WARNING,
            "retrieval_insufficient",
            route=route_name,
            ablation=ablation,
            hits=len(hits),
            top_score=round(float(top_score), 4),
        )
        if hits:
            # 有弱命中但不足：给澄清追问而不是死路拒答
            titles = []
            for h in hits:
                t = h.get("doc_title") or h.get("section_path")
                if t and t not in titles:
                    titles.append(t)
            extras["followups"] = [f"你是想问《{t}》里的具体规定吗？" for t in titles[:3]]
            return (
                route_name,
                [],
                (_CLARIFY_ANSWER, Confidence(level="low", reason="命中分数不足，建议换个说法")),
                extras,
            )
        return route_name, [], (_REFUSE_ANSWER, Confidence(level="low", reason="知识库中没有足够依据")), extras
    return route_name, hits, None, extras


def _grade(
    streamed: Any,
    hits: list[Any],
    ablation: str | None = None,
) -> tuple[Confidence, list[dict[str, str]]]:
    """按引用校验结果给出置信度；模型不再自评。

    `no_cite` 模式下仍计算校验问题供评测统计，但不据此降级。
    """
    answer = streamed.result["answer"]
    citation_texts = {index: hit["text"] for index, hit in enumerate(hits, 1)}
    problems = get_state()["service"].verify(answer, citation_texts)
    sentences = split_sentences(answer)
    sentence_count = max(1, len(sentences))
    verifiable = [s for s in sentences if len(re.sub(r"\[\d+\]", "", s).strip()) >= 12]
    if ablation == "no_cite":
        level = "high" if streamed.from_llm and answer.strip() else streamed.result["confidence"]
    elif streamed.from_llm:
        if "没查到" in answer or not cited_indices(answer):
            level = "low"
        elif not verifiable:
            # 没有可校验的事实陈述（极短回答），不能评"高可信"
            level = "low"
        elif not problems:
            level = "high"
        elif len(problems) <= max(1, sentence_count // 2):
            level = "medium"
        else:
            level = "low"
    else:
        level = streamed.result["confidence"]
        if len(problems) > max(1, sentence_count // 2):
            level = "low"
    return Confidence(level=level, reason=_confidence_reason(level)), problems


def _record_latency(started: float) -> int:
    latency = int((time.time() - started) * 1000)
    _LATENCIES.append(latency)
    del _LATENCIES[:-200]
    return latency


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _ask_stream(query: str, ablation: str | None = None) -> Any:
    """SSE 事件流：meta → citations → delta* → final（出错時 error）。"""
    started = time.time()
    msg_id = f"m_{uuid.uuid4().hex[:12]}"
    try:
        route_name, hits, early, extras = _plan_ask(query, ablation)
        yield _sse("meta", {"msg_id": msg_id, "route": route_name})
        citations = _build_citations(hits)
        problems: list[dict[str, str]] = []
        if early is not None:
            answer, confidence = early
            yield _sse("delta", {"text": answer})
            citations = []
        else:
            yield _sse("citations", [item.model_dump() for item in citations])
            streamed = get_state()["generator"].stream(
                query, hits, allow_empty=(ablation == "no_retrieval")
            )
            for piece in streamed:
                yield _sse("delta", {"text": piece})
            answer = streamed.result["answer"]
            confidence, problems = _grade(streamed, hits, ablation)
        response = AskResponse(
            msg_id=msg_id,
            route=route_name,  # type: ignore[arg-type]
            answer=answer,
            citations=citations,
            checklist=extras.get("checklist", []),
            steps=extras.get("steps", []),
            matter=extras.get("matter"),
            confidence=confidence,
            followups=extras.get("followups", []),
            problems=[CitationProblemOut(**item) for item in problems],
            latency_ms=_record_latency(started),
            ablation=ablation,
        )
        yield _sse("final", response.model_dump())
    except Exception as exc:  # noqa: BLE001
        _log_event(logging.ERROR, "ask_stream_failed", ablation=ablation, error=type(exc).__name__)
        yield _sse("error", {"detail": "生成失败，请重试"})


# /api/ask 限流（令牌桶，20 次/分钟/IP）
_ASK_BUCKETS: dict[str, tuple[float, int]] = {}  # IP -> (last_refill, tokens)
_ASK_LOCK = threading.Lock()


def _check_ask_rate(ip: str) -> None:
    """令牌桶限流：每 IP 20 次/分钟。"""
    now = time.time()
    max_tokens = 20
    refill_rate = max_tokens / 60.0  # 每秒补充速率
    with _ASK_LOCK:
        last, tokens = _ASK_BUCKETS.get(ip, (now, max_tokens))
        elapsed = now - last
        tokens = min(max_tokens, tokens + elapsed * refill_rate)
        if tokens < 1:
            raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
        _ASK_BUCKETS[ip] = (now, tokens - 1)


@app.post(
    "/api/ask",
    response_model=AskResponse,
    summary="问答主入口",
)
def ask(req: AskRequest, request: Request) -> Any:
    """完成路由、检索、生成、引用校验与卡片组装。

    `stream=true` 时返回 `text/event-stream`，事件依次为
    meta、citations、delta（多次）、final；`stream=false` 返回完整 JSON。
    """
    ip = request.client.host if request.client else "unknown"
    _check_ask_rate(ip)

    query = req.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="query 不能为空")

    if req.stream:
        return StreamingResponse(
            _ask_stream(query, req.ablation),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    started = time.time()
    route_name, hits, early, extras = _plan_ask(query, req.ablation)
    problems: list[dict[str, str]] = []
    if early is not None:
        answer, confidence = early
        citations: list[Citation] = []
    else:
        streamed = get_state()["generator"].stream(
            query, hits, allow_empty=(req.ablation == "no_retrieval")
        )
        for _ in streamed:
            pass
        answer = streamed.result["answer"]
        confidence, problems = _grade(streamed, hits, req.ablation)
        citations = _build_citations(hits)
    return AskResponse(
        msg_id=f"m_{uuid.uuid4().hex[:12]}",
        route=route_name,  # type: ignore[arg-type]
        answer=answer,
        citations=citations,
        checklist=extras.get("checklist", []),
        steps=extras.get("steps", []),
        matter=extras.get("matter"),
        confidence=confidence,
        followups=extras.get("followups", []),
        problems=[CitationProblemOut(**item) for item in problems],
        latency_ms=_record_latency(started),
        ablation=req.ablation,
    )


def _sop_response(session_id: str, state: SessionState, turn: dict[str, Any], status: str = "active", message: str = "") -> SOPResponse:
    return SOPResponse(
        session_id=session_id,
        matter_id=turn["matter_id"],
        matter_name=turn["matter_name"],
        ask=turn["ask"],
        current_slot=turn["current_slot"],
        missing_slots=turn["missing_slots"],
        checklist=turn["checklist"],
        steps=turn["steps"],
        office=turn["office"],
        deadline=turn["deadline"],
        done=turn["done"],
        status=status,
        slots=dict(state["slots"]),
        draft_notice=turn["draft_notice"],
        message=message,
    )


@app.get("/api/matters", response_model=MatterListResponse, summary="办事事项列表")
def list_matters() -> MatterListResponse:
    """返回可启动的办事向导事项，不暴露槽位的用户回答。"""
    matters = []
    for matter in SOP_ENGINE.list_matters():
        matters.append({
            "id": matter["id"], "name": matter["name"], "aliases": matter["aliases"],
            "draft_notice": matter["draft_notice"], "source_title": matter["source_title"],
        })
    return MatterListResponse(matters=matters)


@app.post("/api/sop/start", response_model=SOPResponse, summary="开始办事向导")
def sop_start(req: SOPStartRequest) -> SOPResponse:
    """创建会话并返回第一个槽位问题。"""
    session_id = req.session_id or f"s_{uuid.uuid4().hex[:12]}"
    try:
        matter = SOP_ENGINE.get(req.matter_id)
        turn = SOP_ENGINE.start(req.matter_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="事项不存在") from exc
    state: SessionState = {
        "session_id": session_id, "route": "procedure", "matter_id": matter["id"],
        "slots": {}, "history": [], "current_slot": turn["current_slot"], "status": "active",
    }
    session_store.save(session_id, state)
    return _sop_response(session_id, state, turn)


@app.post("/api/sop/{session_id}/step", response_model=SOPResponse, summary="提交向导槽位")
def sop_step(session_id: str, req: SOPStepRequest) -> SOPResponse:
    """提交当前问题的回答；支持“上一步”。"""
    if req.session_id != session_id:
        raise HTTPException(status_code=400, detail="路径和请求体 session_id 不一致")
    state = session_store.get(session_id)
    if not state or state.get("status") != "active":
        raise HTTPException(status_code=404, detail="向导会话不存在或已结束")
    command = req.value.strip()
    if command in {"取消", "退出", "不办了"}:
        matter = SOP_ENGINE.get(state["matter_id"] or "")
        session_store.delete(session_id)
        turn = SOP_ENGINE.start(matter["id"])
        return _sop_response(session_id, {**state, "status": "cancelled"}, turn, status="cancelled", message="向导已取消")
    if command in {"重来", "重新开始"}:
        turn = SOP_ENGINE.start(state["matter_id"] or "")
        state["slots"] = {}
        state["history"] = []
        state["current_slot"] = turn["current_slot"]
        session_store.save(session_id, state)
        return _sop_response(session_id, state, turn, message="已清空此前回答，从头开始。")
    if command in {"换话题", "回到对话"}:
        matter = SOP_ENGINE.get(state["matter_id"] or "")
        session_store.delete(session_id)
        turn = SOP_ENGINE.start(matter["id"])
        return _sop_response(session_id, {**state, "status": "cancelled"}, turn, status="cancelled", message="已退出向导，可以在对话页继续提问。")
    try:
        if command in {"上一步", "返回上一步"}:
            turn = SOP_ENGINE.back(state)
        else:
            if not state.get("current_slot"):
                raise ValueError("该向导已经完成")
            turn = SOP_ENGINE.step(state, state["current_slot"], req.value)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if turn["done"]:
        state["status"] = "completed"
    session_store.save(session_id, state)
    return _sop_response(session_id, state, turn, status=state["status"])


@app.post("/api/sop/{session_id}/cancel", response_model=SOPResponse, summary="取消办事向导")
def sop_cancel(session_id: str) -> SOPResponse:
    """结束并删除向导会话。"""
    state = session_store.get(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="向导会话不存在")
    matter = SOP_ENGINE.get(state["matter_id"] or "")
    session_store.delete(session_id)
    turn = SOP_ENGINE.start(matter["id"])
    return _sop_response(session_id, {**state, "status": "cancelled"}, turn, status="cancelled", message="向导已取消")


# ---------------------------------------------------------------------------
# 工具接口
# ---------------------------------------------------------------------------
@app.get(
    "/api/tools/{name}",
    response_model=ToolResponse,
    summary="工具调用",
)
def call_tool_endpoint(
    name: str,
    city: str | None = None,
    keyword: str | None = None,
    month: str | None = None,
    dept: str | None = None,
    building: str | None = None,
) -> ToolResponse:
    """按工具名执行查询；当前只接通 Open-Meteo 天气。"""
    allowed = {
        "weather": {"city": city},
        "calendar": {"keyword": keyword, "month": month},
        "contact": {"dept": dept},
        "classroom": {"building": building},
    }
    if name not in allowed:
        raise HTTPException(status_code=404, detail=f"未知工具：{name}")
    if name != "weather":
        raise HTTPException(status_code=501, detail=f"{name} 工具尚未实现（数据源待确认）")
    params = {key: value for key, value in allowed[name].items() if value is not None}
    if not city:
        raise HTTPException(status_code=422, detail="查询天气必须提供 city 参数，不能默认地点")
    try:
        result = call_tool(name, params, timeout=config.tool_timeout())
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail=f"{name} 工具尚未实现") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ToolResponse(**result)


# ---------------------------------------------------------------------------
# 反馈接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/feedback",
    response_model=FeedbackResponse,
    summary="用户反馈",
)
def feedback(req: FeedbackRequest) -> FeedbackResponse:
    """记录用户对回答的评价，每个 msg_id 只保存最新一条。"""
    if not req.msg_id.strip():
        raise HTTPException(status_code=422, detail="msg_id 不能为空")
    save_feedback(req.msg_id, req.rating, req.comment)
    return FeedbackResponse(ok=True)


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
        model=config.llm_model() if llm is not None else None,
        avg_latency_ms=int(sum(recent) / len(recent)) if recent else None,
    )


# ---------------------------------------------------------------------------
# 日志管理接口
# ---------------------------------------------------------------------------
@app.get(
    "/api/admin/logs",
    response_model=LogListResponse,
    summary="日志文件列表",
    dependencies=[Depends(require_admin)],
)
def admin_logs() -> LogListResponse:
    """返回按日切分的日志文件与目录概况。"""
    files = list_log_files()
    return LogListResponse(
        directory=str(log_dir()),
        retention_days=config.log_retention_days(),
        total_size_bytes=sum(item["size_bytes"] for item in files),
        file_count=len(files),
        files=[LogFileInfo(**item) for item in files],
    )


@app.delete(
    "/api/admin/logs",
    response_model=LogDeleteResponse,
    summary="清空全部日志",
    dependencies=[Depends(require_admin)],
)
def admin_logs_clear() -> LogDeleteResponse:
    """删除全部日志文件。"""
    return LogDeleteResponse(ok=True, deleted=clear_log_files())


@app.get(
    "/api/admin/logs/{name}",
    response_model=LogContentResponse,
    summary="日志内容",
    dependencies=[Depends(require_admin)],
)
def admin_log_content(
    name: str,
    limit: int = 200,
    level: str | None = None,
    event: str | None = None,
    keyword: str | None = None,
) -> LogContentResponse:
    """读取日志文件最近 N 行，可按级别、事件、关键词筛选。"""
    levels = [item.strip() for item in (level or "").split(",") if item.strip()]
    try:
        data = read_log_file(
            name,
            limit=max(1, min(limit, 2000)),
            levels=levels,
            event=event,
            keyword=keyword,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="日志文件不存在") from exc
    return LogContentResponse(
        name=data["name"],
        scanned=data["scanned"],
        returned=data["returned"],
        entries=[LogEntry(**item) for item in data["entries"]],
    )


@app.delete(
    "/api/admin/logs/{name}",
    response_model=LogDeleteResponse,
    summary="删除单个日志文件",
    dependencies=[Depends(require_admin)],
)
def admin_log_delete(name: str) -> LogDeleteResponse:
    """删除指定日期的日志文件。"""
    try:
        delete_log_file(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="日志文件不存在") from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"文件被占用，无法删除：{exc}") from exc
    return LogDeleteResponse(ok=True, name=name, deleted=1)


# ---------------------------------------------------------------------------
# 评测汇总
# ---------------------------------------------------------------------------
@app.get(
    "/api/eval/summary",
    response_model=EvalSummaryResponse,
    summary="评测汇总",
)
def eval_summary() -> EvalSummaryResponse:
    """读取 `eval/results/summary.json`；不存在时返回 available=False。"""
    path = config.eval_summary_path()
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return EvalSummaryResponse(available=False)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        _log_event(logging.WARNING, "eval_summary_unreadable", path=str(path))
        return EvalSummaryResponse(available=False)
    return EvalSummaryResponse(
        available=True,
        generated_at=data.get("generated_at"),
        total_questions=int(data.get("total_questions", 0)),
        run_meta=data.get("run_meta", {}),
        compare_rag=[EvalModeMetric(**item) for item in data.get("compare_rag", [])],
        compare_recall=[EvalModeMetric(**item) for item in data.get("compare_recall", [])],
        ablation=[EvalModeMetric(**item) for item in data.get("ablation", [])],
    )


# ---------------------------------------------------------------------------
# 知识库管理接口
# ---------------------------------------------------------------------------
@app.post(
    "/api/upload",
    response_model=UploadResponse,
    summary="上传文档",
    dependencies=[Depends(require_admin)],
)
def upload(
    file: UploadFile = File(...),
    dept: str = Form(...),
    effective_date: str = Form(...),
    title: str | None = Form(default=None),
    audience: str | None = Form(default=None),
    source_url: str | None = Form(default=None),
) -> UploadResponse:
    """保存上传文件并创建后台入库任务。"""
    if not dept.strip():
        raise HTTPException(status_code=400, detail="dept 不能为空")
    if not effective_date.strip():
        raise HTTPException(status_code=400, detail="effective_date 不能为空")
    try:
        datetime.strptime(effective_date.strip(), "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="effective_date 需为 YYYY-MM-DD") from exc
    name = file.filename or "upload.bin"
    if Path(name).suffix.lower() not in (".pdf", ".docx", ".txt", ".md"):
        raise HTTPException(status_code=400, detail="仅支持 pdf/docx/txt/md")
    data = file.file.read()
    max_size = 20 * 1024 * 1024  # 20 MB
    if len(data) > max_size:
        raise HTTPException(status_code=413, detail=f"文件超过 {max_size // 1024 // 1024} MB 限制")
    if not data:
        raise HTTPException(status_code=400, detail="文件是空的")
    path = manage.save_upload(name, data)
    meta = {
        "original_file": name,
        "dept": dept.strip(),
        "effective_date": effective_date.strip(),
        "title": (title or "").strip() or None,
        "audience": audience,
        "source_url": (source_url or "").strip() or None,
    }
    task_id = _create_task(path.name, meta["title"] or path.stem)
    threading.Thread(target=_run_ingest_task, args=(task_id, path, meta), daemon=True).start()
    return UploadResponse(ok=True, task_id=task_id)


@app.post(
    "/api/ingest",
    response_model=IngestResponse,
    summary="重新入库",
    dependencies=[Depends(require_admin)],
)
def ingest(req: IngestRequest) -> IngestResponse:
    """扫描原始目录并重建知识库。"""
    result = build_knowledge_base(
        raw_dir=DATA_DIR / "raw",
        parsed_dir=DATA_DIR / "parsed",
        chunks_path=DATA_DIR / "chunks.jsonl",
        mode=req.mode,
        dry_run=req.dry_run,
    )
    if not req.dry_run:
        _reload_state()
    return IngestResponse(
        ok=True,
        docs=int(result["docs"]),
        chunks=int(result["chunks"]),
    )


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
            original_file=doc.get("original_file"),
            audience=doc.get("audience", []),
            superseded_by=doc.get("superseded_by"),
            uploaded_at=doc.get("uploaded_at"),
        )
        for doc in meta.get("docs", [])
    ]
    return DocsResponse(
        docs=doc_infos,
        chunks=int(meta.get("chunks", 0)),
        built_at=meta.get("built_at"),
        errors=meta.get("errors", []),
    )


@app.get(
    "/api/admin/tasks",
    response_model=TaskListResponse,
    summary="入库任务列表",
    dependencies=[Depends(require_admin)],
)
def admin_tasks() -> TaskListResponse:
    """返回最近的入库任务。"""
    return TaskListResponse(tasks=[TaskInfo(**task) for task in _task_list()])


@app.get(
    "/api/admin/tasks/{task_id}",
    response_model=TaskInfo,
    summary="入库任务详情",
    dependencies=[Depends(require_admin)],
)
def admin_task(task_id: str) -> TaskInfo:
    """返回单个入库任务。"""
    for task in _task_list():
        if task["task_id"] == task_id:
            return TaskInfo(**task)
    raise HTTPException(status_code=404, detail="任务不存在")


@app.get(
    "/api/docs/{doc_id}/chunks",
    response_model=DocChunksResponse,
    summary="文档切块预览",
    dependencies=[Depends(require_admin)],
)
def doc_chunks(doc_id: str) -> DocChunksResponse:
    """返回指定文档的全部知识块。"""
    if not any(doc.get("doc_id") == doc_id for doc in _load_docs().get("docs", [])):
        raise HTTPException(status_code=404, detail="文档不存在")
    chunks = manage.get_doc_chunks(doc_id)
    return DocChunksResponse(
        doc_id=doc_id,
        chunks=[
            DocChunk(
                chunk_id=chunk["chunk_id"],
                page=chunk.get("page"),
                section_path=chunk.get("section_path", ""),
                text=chunk.get("text", ""),
                status=chunk.get("status", "有效"),
            )
            for chunk in chunks
        ],
    )


@app.post(
    "/api/docs/{doc_id}/disable",
    response_model=DisableResponse,
    summary="禁用文档",
    dependencies=[Depends(require_admin)],
)
def disable_doc(doc_id: str) -> DisableResponse:
    """把文档标为已失效并从检索中排除。"""
    try:
        manage.disable_document(doc_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="文档不存在") from exc
    _reload_state()
    return DisableResponse(ok=True, doc_id=doc_id)


# ---------------------------------------------------------------------------
# 通知接口
# ---------------------------------------------------------------------------
def _doc_title_of(doc_id: str | None) -> str | None:
    """按文档 ID 查标题；不存在时抛出 400。"""
    if not doc_id:
        return None
    for doc in _load_docs().get("docs", []):
        if doc.get("doc_id") == doc_id:
            return doc.get("title")
    raise HTTPException(status_code=400, detail="关联的文档不存在")


@app.get(
    "/api/notices",
    response_model=NoticeListResponse,
    summary="通知列表（对外）",
)
def list_public_notices(category: str | None = None, limit: int = 20) -> NoticeListResponse:
    """返回上线且未过期的通知：置顶在前，其次按发布时间从新到旧。"""
    items = notices_store.list_notices(category=category, limit=max(1, min(limit, 100)))
    return NoticeListResponse(notices=[NoticeInfo(**item) for item in items])


@app.get(
    "/api/admin/notices",
    response_model=NoticeListResponse,
    summary="通知列表（管理端）",
    dependencies=[Depends(require_admin)],
)
def list_admin_notices() -> NoticeListResponse:
    """返回全部通知，含已下线与已过期。"""
    items = notices_store.list_notices(include_hidden=True)
    return NoticeListResponse(notices=[NoticeInfo(**item) for item in items])


@app.post(
    "/api/admin/notices",
    response_model=NoticeInfo,
    summary="发布通知",
    dependencies=[Depends(require_admin)],
)
def create_notice(req: NoticeCreateRequest) -> NoticeInfo:
    """管理员手动发布一条通知。"""
    doc_title = _doc_title_of(req.doc_id)
    try:
        item = notices_store.create_notice(
            title=req.title,
            content=req.content,
            dept=req.dept,
            category=req.category,
            pinned=req.pinned,
            expires_at=req.expires_at,
            doc_id=req.doc_id,
            doc_title=doc_title,
            link=req.link,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return NoticeInfo(**item)


@app.put(
    "/api/admin/notices/{notice_id}",
    response_model=NoticeInfo,
    summary="编辑或下线通知",
    dependencies=[Depends(require_admin)],
)
def update_notice(notice_id: str, req: NoticeUpdateRequest) -> NoticeInfo:
    """修改通知字段；status 传“已下线”即下线，传“上线”即重新上线。"""
    fields = req.model_dump(exclude_none=True)
    if "doc_id" in fields:
        fields["doc_title"] = _doc_title_of(fields["doc_id"])
    try:
        item = notices_store.update_notice(notice_id, **fields)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="通知不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return NoticeInfo(**item)


@app.delete(
    "/api/admin/notices/{notice_id}",
    response_model=NoticeDeleteResponse,
    summary="删除通知",
    dependencies=[Depends(require_admin)],
)
def delete_notice(notice_id: str) -> NoticeDeleteResponse:
    """永久删除一条通知。"""
    try:
        notices_store.delete_notice(notice_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="通知不存在") from exc
    return NoticeDeleteResponse(ok=True, notice_id=notice_id)


# ---------------------------------------------------------------------------
# 管理端登录
# ---------------------------------------------------------------------------

def _safe_compare(a: str, b: str) -> bool:
    """常量时间比较；统一编码为 UTF-8 bytes，避免非 ASCII 口令抛 TypeError。"""
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def _hash_password(password: str) -> str:
    """scrypt 哈希，返回 'scrypt:<salt_hex>:<hash_hex'。"""
    import hashlib
    import os
    salt = os.urandom(16)
    hashed = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt:{salt.hex()}:{hashed.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    """校验口令与哈希。stored 格式 'scrypt:<salt_hex>:<hash_hex>'。"""
    import hashlib
    if not stored.startswith("scrypt:"):
        return False
    parts = stored.split(":")
    if len(parts) != 3:
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return secrets.compare_digest(actual, expected)
    except Exception:  # noqa: BLE001
        return False


# 失败计数与锁定（进程内，单实例）
_LOGIN_FAILS: dict[str, int] = {}  # IP -> 失败次数
_LOGIN_LOCKED: dict[str, float] = {}  # IP -> 解锁时间戳
_LOGIN_LOCK = threading.Lock()


def _check_rate_limit(ip: str) -> None:
    """登录失败限速：同 IP 累计 10 次失败锁定 15 分钟。"""
    now = time.time()
    with _LOGIN_LOCK:
        if ip in _LOGIN_LOCKED:
            if now < _LOGIN_LOCKED[ip]:
                remain = int(_LOGIN_LOCKED[ip] - now)
                raise HTTPException(status_code=429, detail=f"失败次数过多，请 {remain} 秒后重试")
            del _LOGIN_LOCKED[ip]
            _LOGIN_FAILS.pop(ip, None)


def _record_fail(ip: str) -> None:
    """记录失败，累计 10 次锁定 15 分钟。"""
    with _LOGIN_LOCK:
        _LOGIN_FAILS[ip] = _LOGIN_FAILS.get(ip, 0) + 1
        if _LOGIN_FAILS[ip] >= 10:
            _LOGIN_LOCKED[ip] = time.time() + 900
            _log_event(logging.WARNING, "login_locked", ip=ip, fails=_LOGIN_FAILS[ip])


def _reset_fail(ip: str) -> None:
    """成功登录，清空失败计数。"""
    with _LOGIN_LOCK:
        _LOGIN_FAILS.pop(ip, None)
        _LOGIN_LOCKED.pop(ip, None)


@app.post(
    "/api/admin/login",
    response_model=LoginResponse,
    summary="管理员登录",
)
def admin_login(req: LoginRequest, request: Request) -> LoginResponse:
    """用管理端口令换取访问令牌。"""
    ip = request.client.host if request.client else "unknown"
    _check_rate_limit(ip)

    password_hash = config.admin_password_hash()
    password_plain = config.admin_password()

    if not password_hash and not password_plain:
        raise HTTPException(status_code=503, detail="未配置管理员口令")

    # 优先校验哈希，回退到明文比对
    valid = False
    if password_hash:
        valid = _verify_password(req.password, password_hash)
    elif password_plain:
        valid = _safe_compare(req.password, password_plain)

    if not valid:
        _record_fail(ip)
        raise HTTPException(status_code=401, detail="管理员口令错误")

    _reset_fail(ip)
    token, ttl = _issue_token()
    return LoginResponse(token=token, expires_in=ttl)


@app.post(
    "/api/admin/logout",
    response_model=LogoutResponse,
    summary="管理员登出",
    dependencies=[Depends(require_admin)],
)
def admin_logout(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> LogoutResponse:
    """撤销当前管理员令牌。"""
    with _TOKEN_LOCK:
        _TOKENS.pop(x_admin_token or "", None)
    return LogoutResponse()


if __name__ == "__main__":
    # 读取 .env 的 API_HOST / API_PORT，等价于 uvicorn 命令行启动
    import uvicorn

    uvicorn.run(app, host=config.api_host(), port=config.api_port())
