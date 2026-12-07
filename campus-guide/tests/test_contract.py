# -*- coding: utf-8 -*-
"""接口契约测试：OpenAPI 中必须出现全部对外路径。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api import app

client = TestClient(app)

EXPECTED_PATHS = {
    "/api/health",
    "/api/search",
    "/api/ask",
    "/api/tools/{name}",
    "/api/feedback",
    "/api/stats",
    "/api/upload",
    "/api/ingest",
    "/api/docs",
    "/api/admin/login",
    "/api/admin/logout",
    "/api/admin/tasks",
    "/api/admin/tasks/{task_id}",
    "/api/docs/{doc_id}/chunks",
    "/api/docs/{doc_id}/disable",
    "/api/notices",
    "/api/admin/notices",
    "/api/admin/notices/{notice_id}",
    "/api/matters",
    "/api/sop/start",
    "/api/sop/{session_id}/step",
    "/api/sop/{session_id}/cancel",
}


def test_openapi_contains_all_paths() -> None:
    """十个对外路径必须全部登记。"""
    spec = client.get("/openapi.json").json()
    assert EXPECTED_PATHS <= set(spec["paths"])


def test_core_response_models_are_declared() -> None:
    """核心接口必须声明响应模型。"""
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]
    for name in ("SearchResponse", "AskResponse", "DocsResponse", "StatsResponse"):
        assert name in schemas
