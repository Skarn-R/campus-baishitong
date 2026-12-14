# -*- coding: utf-8 -*-
"""接口层公共部件：应用状态、知识库加载、后台任务、日志与响应辅助。

本模块被各路由模块共享，不定义任何 HTTP 路由，避免循环导入。
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

import config
from agent.generate import AnswerGenerator
from agent.llm import load_llm_from_env
from agent.logging_setup import setup_logging
from agent.router import IntentRouter
from kb import manage
from retrieval.embed import create_embedder
from retrieval.hybrid import HybridRetriever
from retrieval.rerank import LocalOverlapReranker
from retrieval.service import RetrievalService
from retrieval.store import create_chroma_client, get_or_create_collection

API_VERSION = "0.2.0"
"""对外声明的接口版本；健康检查与 OpenAPI 共用同一常量。"""

ROOT = Path(__file__).resolve().parents[2]
"""campus-guide 项目根目录。"""

DATA_DIR = ROOT / "data"
MATTERS_DIR = Path(__file__).resolve().parents[1] / "sop" / "matters"

logger = setup_logging()


def _sop_engine() -> Any:
    """惰性创建办事向导引擎；YAML 只在首次使用时读取一次。"""
    global _SOP_ENGINE
    if _SOP_ENGINE is None:
        from agent.sop.engine import SOPEngine

        _SOP_ENGINE = SOPEngine(MATTERS_DIR)
    return _SOP_ENGINE


_SOP_ENGINE: Any = None


def sop_engine() -> Any:
    """返回全局办事向导引擎。"""
    return _sop_engine()


def find_matter(query: str) -> Any:
    """按问句匹配办事事项；无匹配返回 None。"""
    return _sop_engine().find(query)


def log_event(level: int, event: str, **fields: Any) -> None:
    """输出一行结构化日志；不包含用户问题原文与个人信息。"""
    payload = {"event": event, **fields}
    logger.log(level, json.dumps(payload, ensure_ascii=False))


_LOCK = threading.Lock()
_STATE: dict[str, Any] = {}
_LATENCIES: list[int] = []


def load_chunks() -> list[dict[str, Any]]:
    """读取知识块文件；不存在时返回空列表。"""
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


def load_docs() -> dict[str, Any]:
    """读取文档清单；不存在时返回空结构。"""
    path = DATA_DIR / "docs.json"
    if not path.exists():
        return {"docs": [], "chunks": 0, "built_at": None, "errors": []}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def doc_title_of(doc_id: str | None) -> str | None:
    """按文档 ID 查标题；不存在时抛出 HTTPException 400。"""
    if not doc_id:
        return None
    for doc in load_docs().get("docs", []):
        if doc.get("doc_id") == doc_id:
            return doc.get("title")
    raise HTTPException(status_code=400, detail="关联的文档不存在")


def build_state() -> dict[str, Any]:
    """构建检索、路由与生成所需的运行时状态。"""
    chunks = load_chunks()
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
            log_event(logging.WARNING, "vector_store_unavailable", fallback="bm25_only")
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
    """惰性构建并复用运行时状态。"""
    with _LOCK:
        if not _STATE:
            _STATE.update(build_state())
        return _STATE


def reload_state() -> None:
    """重建运行时状态；先在锁外构建，失败不影响在途请求。"""
    new_state = build_state()
    with _LOCK:
        _STATE.clear()
        _STATE.update(new_state)


def close_llm_clients() -> None:
    """应用关闭时释放模型 HTTP 连接池。"""
    with _LOCK:
        llm = _STATE.get("llm")
    close = getattr(llm, "close", None)
    if callable(close):
        close()


def confidence_reason(level: str) -> str:
    """把置信度映射为面向用户的说明文案。"""
    return {
        "high": "材料直接支撑",
        "medium": "材料部分支撑，需要推断",
        "low": "材料支撑不足",
    }.get(level, "材料部分支撑")


def record_latency(started: float) -> int:
    """记录一次请求耗时（毫秒），只保留最近 200 条用于统计。"""
    latency = int((time.time() - started) * 1000)
    _LATENCIES.append(latency)
    del _LATENCIES[:-200]
    return latency


def recent_latencies(limit: int = 50) -> list[int]:
    """返回最近若干次请求耗时。"""
    return _LATENCIES[-limit:]


# ---------------------------------------------------------------------------
# 入库任务
# ---------------------------------------------------------------------------
_TASKS: dict[str, dict[str, Any]] = {}
_TASK_LOCK = threading.Lock()


def create_task(file_name: str, title: str | None) -> str:
    """登记一个异步入库任务并返回任务 ID。"""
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


def update_task(task_id: str, **fields: Any) -> None:
    """更新任务状态字段。"""
    with _TASK_LOCK:
        task = _TASKS.get(task_id)
        if task:
            task.update(fields)


def task_list() -> list[dict[str, Any]]:
    """返回全部任务，按创建时间从新到旧。"""
    with _TASK_LOCK:
        return [
            dict(task)
            for task in sorted(_TASKS.values(), key=lambda item: item["created_at"], reverse=True)
        ]


def run_ingest_task(task_id: str, path: Path, meta: dict[str, Any]) -> None:
    """后台线程入口：入库单个文档并刷新运行时状态。"""
    update_task(task_id, status="解析中", progress=10)
    try:
        result = manage.ingest_document(path, meta)
        message = f"新增 {result['chunks']} 块"
        if result["superseded"]:
            message += f"，替代 {len(result['superseded'])} 个旧版本"
        update_task(
            task_id,
            status="已完成",
            progress=100,
            message=message,
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
        reload_state()
    except Exception as exc:  # noqa: BLE001
        update_task(
            task_id,
            status="失败",
            message=str(exc),
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )
