# -*- coding: utf-8 -*-
"""骨架冒烟测试：健康检查、已实现接口与仍未实现的接口。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agent.api import app

client = TestClient(app)


def test_health_returns_200() -> None:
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
def test_implemented_endpoints_return_200(method: str, path: str, kwargs: dict) -> None:
    """最小闭环接口应返回 200，即使知识库为空。"""
    response = client.request(method, path, **kwargs)
    assert response.status_code == 200, response.text


def test_ask_returns_structured_answer() -> None:
    """问答响应必须包含路由、答案与置信度。"""
    response = client.post("/api/ask", json={"query": "校园卡丢了去哪补？"})
    assert response.status_code == 200
    body = response.json()
    assert body["route"] in ("qa", "procedure", "chitchat", "invalid")
    assert "answer" in body
    assert body["confidence"]["level"] in ("high", "medium", "low")


CASES = [
    ("get", "/api/tools/weather", {"params": {"city": "南宁"}}),
    ("post", "/api/feedback", {"json": {"msg_id": "m", "rating": "up"}}),
    ("post", "/api/upload", {"files": {"file": ("a.txt", b"x", "text/plain")}}),
    ("post", "/api/ingest", {"json": {"mode": "full"}}),
    ("post", "/api/admin/login", {"json": {"password": "p"}}),
]


@pytest.mark.parametrize("method,path,kwargs", CASES)
def test_remaining_endpoints_return_501(method: str, path: str, kwargs: dict) -> None:
    """本轮范围外的接口仍返回 501。"""
    response = client.request(method, path, **kwargs)
    assert response.status_code == 501, response.text
