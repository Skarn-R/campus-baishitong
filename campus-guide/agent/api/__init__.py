# -*- coding: utf-8 -*-
"""编排层：FastAPI 应用组装入口。

本包按业务域拆分路由：
    - `routers/search.py`   检索        POST /api/search
    - `routers/ask.py`      问答        POST /api/ask（含 SSE）
    - `routers/sop.py`      办事向导    /api/matters、/api/sop/*
    - `routers/sop_admin.py` 事项管理   /api/admin/sop/*
    - `routers/tools.py`    工具        GET /api/tools/{name}
    - `routers/kb.py`       公开文档与引用  /api/docs、/api/citations/*
    - `routers/kb_admin.py` 知识库管理  /api/admin/kb/*
    - `routers/notices.py`  通知        /api/notices、/api/admin/notices
    - `routers/campus.py`   校园内容    /api/campus/*、/api/admin/campus/*
    - `routers/auth.py`     管理认证    /api/admin/login、/api/admin/logout
    - `routers/logs.py`     日志管理    /api/admin/logs*
    - `routers/eval.py`     评测汇总    GET /api/eval/summary
    - `routers/ops.py`      运维        /api/health、/api/feedback、/api/stats

公共部件在 `common.py`（运行状态、入库任务、日志），接口模型在 `models.py`，
管理端安全在 `security.py`，问答流程编排在 `ask_flow.py`。

`from agent.api import app` 与 `uvicorn agent.api:app` 保持可用；
`python -m agent.api` 会读取 `.env` 的 API_HOST / API_PORT 启动。
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request

import config
from agent.api.common import API_VERSION, bind_knowledge, close_llm_clients, get_state, log_event
from agent.api.routers import ask, auth, campus, eval as eval_router, kb, kb_admin, logs, notices, ops, search, sop, tools
from agent.api.smart_runtime import SmartRuntime
from agent.api.routers import sop_admin
from agent.knowledge.service import KnowledgeService
from kb.database import KnowledgeDatabase
from agent.session import session_store

# 日志管理接口自身的访问不写日志，避免“删日志的日志”反复重建文件。
_LOG_SKIP_PREFIXES = ("/api/admin/logs",)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """后端持有知识库单进程所有权，并管理工作线程和连接池。"""
    database = KnowledgeDatabase(config.kb_database_path())
    with database.owner():
        knowledge = await asyncio.to_thread(KnowledgeService.from_config, database=database)
        runtime = SmartRuntime()
        _app.state.smart_runtime = runtime
        bind_knowledge(knowledge)
        cleanup = asyncio.create_task(session_store.cleanup())
        try:
            await asyncio.to_thread(knowledge.prepare_startup)
            await asyncio.to_thread(knowledge.worker.start)
            await asyncio.to_thread(get_state)
            yield
        finally:
            cleanup.cancel()
            await asyncio.gather(cleanup, return_exceptions=True)
            session_store.expire(all_sessions=True)
            await runtime.close()
            await asyncio.to_thread(knowledge.close)
            del _app.state.smart_runtime
            close_llm_clients()
            bind_knowledge(None)


app = FastAPI(
    lifespan=_lifespan,
    title="校园百事通 API",
    version=API_VERSION,
    description="基于 RAG 的校园智能向导 Agent（最小闭环）",
)


@app.middleware("http")
async def _access_log(request: Request, call_next: Any) -> Any:
    """记录结构化访问日志：方法、路径、状态码、耗时；不记录问题原文与 IP。"""
    request_id = uuid.uuid4().hex[:8]
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed = int((time.perf_counter() - started) * 1000)
        log_event(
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
        log_event(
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


for _router in (
    ops.router,
    search.router,
    ask.router,
    sop.router,
    sop_admin.router,
    tools.router,
    kb.router,
    kb_admin.router,
    notices.router,
    campus.router,
    auth.router,
    logs.router,
    eval_router.router,
):
    app.include_router(_router)


# 兼容旧引用：拆分前这些名字都在 agent.api 顶层，测试与脚本可能直接引用。
from agent.api.ask_flow import (  # noqa: E402
    CHITCHAT_ANSWER,
    CLARIFY_ANSWER,
    INVALID_ANSWER,
    REFUSE_ANSWER,
    build_citations,
    grade,
    plan_ask,
    split_coordinated_query,
)
from agent.api.common import record_latency  # noqa: E402
from agent.api.models import *  # noqa: E402,F401,F403
from agent.api.security import (  # noqa: E402
    hash_password,
    issue_token,
    require_admin,
    revoke_token,
    safe_compare,
    token_ttl,
    verify_password,
)

__all__ = [
    "app",
    "API_VERSION",
    "get_state",
    "plan_ask",
    "grade",
    "build_citations",
    "split_coordinated_query",
    "REFUSE_ANSWER",
    "INVALID_ANSWER",
    "CHITCHAT_ANSWER",
    "CLARIFY_ANSWER",
    "require_admin",
]

# 兼容拆分前的私有函数名：外部脚本或测试可能仍按旧名引用。
_split_coordinated_query = split_coordinated_query
_plan_ask = plan_ask
_grade = grade


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=config.api_host(), port=config.api_port())
