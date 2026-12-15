# -*- coding: utf-8 -*-
"""接口拆分守卫：确认各业务域路由都已注册到 app，防止拆分时漏接。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from agent.api import app
from agent.api.routers import sop_admin
from agent.api.routers import ask, auth, campus, eval as eval_router, kb, kb_admin, logs, notices, ops, search, sop, tools

client = TestClient(app)

ROUTER_EXPECTATIONS = {
    "sop_admin": (sop_admin, {"/api/admin/sop/matters", "/api/admin/sop/matters/{matter_id}",
                              "/api/admin/sop/matters/{matter_id}/publish", "/api/admin/sop/matters/{matter_id}/disable"}),
    "search": (search, {"/api/search"}),
    "ask": (ask, {"/api/ask"}),
    "sop": (sop, {"/api/matters", "/api/sop/start", "/api/sop/{session_id}/step", "/api/sop/{session_id}/cancel",
                  "/api/sop/{session_id}/generate", "/api/sop/{session_id}"}),
    "tools": (tools, {"/api/tools/{name}"}),
    "kb": (kb, {"/api/docs", "/api/citations/{chunk_id}"}),
    "notices": (notices, {"/api/notices", "/api/admin/notices", "/api/admin/notices/{notice_id}"}),
    "kb_admin": (kb_admin, {
        "/api/admin/kb/documents", "/api/admin/kb/documents/{doc_id}/publish",
        "/api/admin/kb/trash/{doc_id}/purge", "/api/admin/kb/indexes/rebuild",
        "/api/admin/kb/publication-batches/preview", "/api/admin/kb/publication-batches/{batch_id}/submit",
        "/api/admin/kb/publication-batches", "/api/admin/kb/publication-batches/{batch_id}",
    }),
    "campus": (campus, {"/api/campus/{section}", "/api/admin/campus/{section}"}),
    "auth": (auth, {"/api/admin/login", "/api/admin/logout"}),
    "logs": (logs, {"/api/admin/logs", "/api/admin/logs/{name}"}),
    "eval": (eval_router, {"/api/eval/summary"}),
    "ops": (ops, {"/api/health", "/api/feedback", "/api/stats"}),
}


def test_all_routers_are_registered() -> None:
    """每个 router 都必须有路由，且全部路径都出现在 OpenAPI 中。"""
    spec_paths = set(client.get("/openapi.json").json()["paths"])
    missing: list[str] = []
    for name, (module, paths) in ROUTER_EXPECTATIONS.items():
        assert module.router.routes, f"{name} router 没有任何路由"
        for path in paths:
            if path not in spec_paths:
                missing.append(f"{name}:{path}")
    assert not missing, f"以下路由未注册到 app：{missing}"


def test_each_router_declares_a_tag() -> None:
    """每个 router 应带业务域标签，便于 Swagger 分组浏览。"""
    for name, (module, _) in ROUTER_EXPECTATIONS.items():
        assert module.router.tags, f"{name} router 缺少 tags"


def test_operations_are_grouped_under_distinct_tags() -> None:
    """OpenAPI 中应出现多个业务域标签，而不是全部挤在一个默认分组。"""
    spec = client.get("/openapi.json").json()
    tags = {
        tag
        for operations in spec["paths"].values()
        for operation in operations.values()
        for tag in operation.get("tags", [])
    }
    assert len(tags) == len(ROUTER_EXPECTATIONS)
    assert tags == {module.router.tags[0] for module, _ in ROUTER_EXPECTATIONS.values()}


def test_operation_count_is_stable() -> None:
    """接口总数守卫。"""
    spec = client.get("/openapi.json").json()
    assert len(spec["paths"]) == 29 + len({route.path for route in kb_admin.router.routes})
    assert sum(len(operations) for operations in spec["paths"].values()) == 36 + len(kb_admin.router.routes)
