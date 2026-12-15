# -*- coding: utf-8 -*-
"""骨架冒烟测试：健康检查、已实现接口、管理员认证与仍为 501 的接口。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent.api import app

@pytest.fixture
def client():
    with TestClient(app) as started:
        yield started


def test_health_returns_200(client) -> None:
    """健康检查应可用。"""
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == app.version


@pytest.mark.parametrize(
    "method,path,kwargs",
    [
        ("post", "/api/search", {"json": {"query": "报销"}}),
        ("post", "/api/ask", {"json": {"query": "报销"}}),
        ("get", "/api/stats", {}),
        ("get", "/api/docs", {}),
    ],
)
def test_implemented_endpoints_return_200(client, method: str, path: str, kwargs: dict) -> None:
    """最小闭环接口应返回 200，即使知识库为空。"""
    response = client.request(method, path, **kwargs)
    assert response.status_code == 200, response.text


def test_ask_returns_structured_answer(client) -> None:
    """问答响应必须包含路由、答案与置信度。"""
    response = client.post("/api/ask", json={"query": "校园卡丢了去哪补？"})
    assert response.status_code == 200
    body = response.json()
    assert body["route"] in ("qa", "procedure", "chitchat", "invalid")
    assert "answer" in body
    assert body["confidence"]["level"] in ("high", "medium", "low")


def test_admin_login_token_and_logout(client, monkeypatch: pytest.MonkeyPatch) -> None:
    """登录签发 token，受保护接口校验 token，登出后失效。"""
    monkeypatch.setenv("ADMIN_PASSWORD", "test-pass")
    assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    login = client.post("/api/admin/login", json={"password": "test-pass"})
    assert login.status_code == 200
    token = login.json()["token"]
    headers = {"X-Admin-Token": token}
    assert client.get("/api/admin/kb/tasks", headers=headers).status_code == 200
    assert client.get("/api/admin/kb/tasks").status_code == 401
    assert client.post("/api/admin/logout", headers=headers).status_code == 200
    assert client.get("/api/admin/kb/tasks", headers=headers).status_code == 401


def test_admin_ingest_requires_token(client) -> None:
    """入库接口必须带管理员 token。"""
    response = client.post("/api/admin/kb/indexes/rebuild")
    assert response.status_code == 401


CASES = [
    ("get", "/api/tools/calendar", {"params": {"keyword": "考试"}}, 501),
    ("get", "/api/tools/contact", {"params": {"dept": "研究生院"}}, 501),
    ("get", "/api/tools/classroom", {"params": {"building": "教学楼"}}, 501),
]


@pytest.mark.parametrize("method,path,kwargs,expected", CASES)
def test_unimplemented_tools_still_return_501(client, method: str, path: str, kwargs: dict, expected: int) -> None:
    """没有约定数据源的校园工具继续返回 501。"""
    response = client.request(method, path, **kwargs)
    assert response.status_code == expected, response.text
