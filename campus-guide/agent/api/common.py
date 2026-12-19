# -*- coding: utf-8 -*-
"""接口层公共部件：应用状态、知识库加载、后台任务、日志与响应辅助。

本模块被各路由模块共享，不定义任何 HTTP 路由，避免循环导入。
"""
from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from agent.knowledge.service import KnowledgeService
from agent.llm import load_llm_from_env
from agent.logging_setup import setup_logging
from agent.sop.engine import SOPEngine
from agent.sop.repository import MatterRepository

API_VERSION = "0.2.0"
"""对外声明的接口版本；健康检查与 OpenAPI 共用同一常量。"""

ROOT = Path(__file__).resolve().parents[2]
"""campus-guide 项目根目录。"""

logger = setup_logging()


def sop_engine() -> SOPEngine:
    """每轮使用同一份已发布目录，下一轮读取最新配置。"""
    service = _KNOWLEDGE
    return SOPEngine(MatterRepository(service.database).list() if service else [])


def find_matter(query: str) -> dict | None:
    return sop_engine().find(query)


def log_event(level: int, event: str, **fields: Any) -> None:
    """输出一行结构化日志；不包含用户问题原文与个人信息。"""
    payload = {"event": event, **fields}
    logger.log(level, json.dumps(payload, ensure_ascii=False))


_LOCK = threading.Lock()
_STATE: dict[str, Any] = {}
_LATENCIES: list[int] = []
_KNOWLEDGE: KnowledgeService | None = None


def bind_knowledge(service: KnowledgeService | None) -> None:
    global _KNOWLEDGE
    with _LOCK:
        _KNOWLEDGE = service
        _STATE.clear()


def knowledge_service() -> KnowledgeService:
    if _KNOWLEDGE is None:
        raise HTTPException(status_code=503, detail="知识库尚未启动")
    return _KNOWLEDGE


def doc_title_of(doc_id: str | None) -> str | None:
    """按文档 ID 查标题；不存在时抛出 HTTPException 400。"""
    if not doc_id:
        return None
    for doc in knowledge_service().public_manifest()["docs"]:
        if doc.get("doc_id") == doc_id:
            return doc.get("title")
    raise HTTPException(status_code=400, detail="关联的文档不存在")


def build_state() -> dict[str, Any]:
    """构建检索与模型客户端所需的运行时状态。"""
    service = knowledge_service()
    llm = load_llm_from_env()
    return {
        "service": service,
        "llm": llm,
    }


def get_state() -> dict[str, Any]:
    """惰性构建并复用运行时状态。"""
    with _LOCK:
        if not _STATE:
            _STATE.update(build_state())
        state = _STATE.copy()
    state["chunks"] = state["service"].retrieval().retriever.chunks
    return state


def _state() -> dict[str, Any]:
    """在调用时解析运行时状态。

    经过 `agent.api` 包属性查找，使测试可以 monkeypatch `agent.api.get_state`
    替换整条依赖链（检索服务、模型客户端），无需改动内部实现。
    """
    from agent.api import get_state as _package_get_state

    return _package_get_state()


def sse(event: str, data: Any) -> str:
    """构造一条 SSE 事件。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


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
