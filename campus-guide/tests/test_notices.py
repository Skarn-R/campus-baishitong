# -*- coding: utf-8 -*-
"""通知模块与流式问答测试。数据写入临时目录，不污染 data/notices.json。"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent.api import app
from kb import notices

client = TestClient(app)


@pytest.fixture
def live_client():
    with TestClient(app) as started:
        yield started


@pytest.fixture(autouse=True)
def isolated_notices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """把通知文件重定向到临时目录。"""
    monkeypatch.setattr(notices, "NOTICES_PATH", tmp_path / "notices.json")


@pytest.fixture()
def admin_headers(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("ADMIN_PASSWORD", "test-pass")
    token = client.post("/api/admin/login", json={"password": "test-pass"}).json()["token"]
    return {"X-Admin-Token": token}


def test_public_list_hides_offline_and_expired_and_sorts_pinned_first() -> None:
    old = notices.create_notice("普通通知", "正文", category="教务")
    pinned = notices.create_notice("置顶通知", "正文", category="后勤", pinned=True)
    notices.create_notice("已过期", "正文", expires_at=(date.today() - timedelta(days=1)).isoformat())
    hidden = notices.create_notice("已下线", "正文")
    notices.update_notice(hidden["notice_id"], status="已下线")

    titles = [item["title"] for item in client.get("/api/notices").json()["notices"]]
    assert titles == ["置顶通知", "普通通知"]
    assert pinned["notice_id"] != old["notice_id"]
    only = client.get("/api/notices", params={"category": "教务"}).json()["notices"]
    assert [item["title"] for item in only] == ["普通通知"]


def test_admin_endpoints_require_token() -> None:
    assert client.get("/api/admin/notices").status_code in (401, 503)
    assert client.post("/api/admin/notices", json={"title": "a", "content": "b"}).status_code in (401, 503)


def test_admin_notice_crud(admin_headers: dict[str, str]) -> None:
    created = client.post(
        "/api/admin/notices",
        headers=admin_headers,
        json={"title": "放假安排", "content": "12 月 31 日放假", "category": "教务", "pinned": True},
    )
    assert created.status_code == 200
    notice_id = created.json()["notice_id"]

    bad = client.post("/api/admin/notices", headers=admin_headers, json={"title": " ", "content": "x"})
    assert bad.status_code == 400
    bad_category = client.post(
        "/api/admin/notices", headers=admin_headers, json={"title": "a", "content": "b", "category": "乱填"}
    )
    assert bad_category.status_code == 400

    offline = client.put(f"/api/admin/notices/{notice_id}", headers=admin_headers, json={"status": "已下线"})
    assert offline.json()["state"] == "已下线"
    assert client.get("/api/notices").json()["notices"] == []
    assert len(client.get("/api/admin/notices", headers=admin_headers).json()["notices"]) == 1

    edited = client.put(
        f"/api/admin/notices/{notice_id}", headers=admin_headers, json={"title": "新标题", "status": "上线"}
    )
    assert edited.json()["title"] == "新标题"

    assert client.delete(f"/api/admin/notices/{notice_id}", headers=admin_headers).status_code == 200
    assert client.delete(f"/api/admin/notices/{notice_id}", headers=admin_headers).status_code == 404


def test_unknown_doc_is_rejected(admin_headers: dict[str, str], live_client: TestClient) -> None:
    response = live_client.post(
        "/api/admin/notices",
        headers=admin_headers,
        json={"title": "a", "content": "b", "doc_id": "no_such_doc"},
    )
    assert response.status_code == 400


def test_auto_notice_for_document_events() -> None:
    doc = {"doc_id": "d1", "title": "差旅费报销办法", "dept": "财务处", "effective_date": "2026-09-01"}
    created = notices.add_auto_notice("新文档发布", doc)
    assert created is not None
    assert created["source"] == "自动" and created["category"] == "财务"
    assert created["title"].startswith("【新文档发布】")
    assert notices.add_auto_notice("文档失效", doc)["doc_id"] == "d1"


def _events(response) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    name = ""
    for line in response.iter_lines():
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            events.append((name, json.loads(line[5:].strip())))
    return events


def test_ask_stream_events_for_refusal(live_client: TestClient) -> None:
    """知识库没有依据的问题：meta → delta → final，且 citations 为空。"""
    with live_client.stream("POST", "/api/ask", json={"query": "学校游泳馆几点开门", "stream": True}) as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _events(response)
    names = [name for name, _ in events]
    assert names[0] == "meta" and names[-1] == "final"
    final = dict(events)["final"]
    assert final["citations"] == [] and final["confidence"]["level"] == "low"
    streamed = "".join(data["text"] for name, data in events if name == "delta")
    assert streamed == final["answer"]


def test_ask_stream_matches_final_answer(live_client: TestClient) -> None:
    """有依据的问题：只在全部 delta 后发送已验证的引用。"""
    with live_client.stream("POST", "/api/ask", json={"query": "缓考怎么申请", "stream": True}) as response:
        events = _events(response)
    names = [name for name, _ in events]
    final = dict(events)["final"]
    assert names.count("citations") == int(bool(final["citations"]))
    if "citations" in names:
        assert names[-2:] == ["citations", "final"]
        assert dict(events)["citations"] == final["citations"]
    import re

    draft = "".join(data["text"] for name, data in events if name == "delta")
    allowed = {c["idx"] for c in final["citations"]}
    assert set(map(int, re.findall(r"\[(\d+)\]", final["answer"]))) == allowed
    assert re.sub(r"\[\d+\]", "", draft).strip() == re.sub(r"\[\d+\]", "", final["answer"]).strip()
    assert final["confidence"]["level"] in ("high", "medium", "low")
