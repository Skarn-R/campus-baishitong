# -*- coding: utf-8 -*-
"""骨架冒烟测试：服务能起，业务接口返回 501。"""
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


CASES = [
    ("post", "/api/search", {"json": {"query": "q"}}),
    ("post", "/api/ask", {"json": {"query": "q"}}),
    ("get", "/api/tools/weather", {"params": {"city": "q"}}),
    ("post", "/api/feedback", {"json": {"msg_id": "m", "rating": "up"}}),
    ("get", "/api/stats", {}),
    ("post", "/api/upload", {"files": {"file": ("a.txt", b"x", "text/plain")}}),
    ("post", "/api/ingest", {"json": {"mode": "full"}}),
    ("get", "/api/docs", {}),
    ("post", "/api/admin/login", {"json": {"password": "p"}}),
]


@pytest.mark.parametrize("method,path,kwargs", CASES)
def test_business_endpoints_return_501(
    method: str,
    path: str,
    kwargs: dict,
) -> None:
    """业务接口在骨架阶段统一返回 501。"""
    response = client.request(method, path, **kwargs)
    assert response.status_code == 501, response.text
