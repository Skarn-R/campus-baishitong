# -*- coding: utf-8 -*-
"""SOP、天气与反馈接口测试。"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from agent.api import app
from agent.tools import weather

client = TestClient(app)


def test_sop_list_and_complete_card_flow() -> None:
    matters = client.get("/api/matters").json()["matters"]
    assert len(matters) == 3
    start = client.post("/api/sop/start", json={"matter_id": "exam_deferment"})
    assert start.status_code == 200
    state = start.json()
    assert state["current_slot"] == "course"
    assert "不是学校正式规定" in state["draft_notice"]

    for answer in ("高等数学", "2026-12-20", "因病"):
        result = client.post(
            f"/api/sop/{state['session_id']}/step",
            json={"session_id": state["session_id"], "value": answer},
        )
        assert result.status_code == 200, result.text
        state = result.json()
    assert state["done"] is True
    assert len(state["checklist"]) == 2
    assert state["status"] == "completed"
    assert client.post(
        f"/api/sop/{state['session_id']}/step",
        json={"session_id": state["session_id"], "value": "another"},
    ).status_code == 404


def test_sop_back_restart_cancel_and_invalid_session() -> None:
    state = client.post("/api/sop/start", json={"matter_id": "travel_reimbursement"}).json()
    sid = state["session_id"]
    step = lambda value: client.post(f"/api/sop/{sid}/step", json={"session_id": sid, "value": value})
    assert step("研究生").json()["current_slot"] == "travel_dates"
    back = step("上一步").json()
    assert back["current_slot"] == "identity" and back["slots"] == {}
    assert step("研究生").status_code == 200
    restarted = step("重来").json()
    assert restarted["current_slot"] == "identity" and restarted["slots"] == {}
    cancelled = step("取消").json()
    assert cancelled["status"] == "cancelled"
    assert client.post(f"/api/sop/{sid}/step", json={"session_id": sid, "value": "x"}).status_code == 404

    mismatch = client.post(f"/api/sop/{sid}/step", json={"session_id": "wrong", "value": "x"})
    assert mismatch.status_code == 400


def test_unknown_matter_and_empty_slot_are_rejected() -> None:
    assert client.post("/api/sop/start", json={"matter_id": "fake"}).status_code == 404
    state = client.post("/api/sop/start", json={"matter_id": "campus_card"}).json()
    result = client.post(
        f"/api/sop/{state['session_id']}/step",
        json={"session_id": state["session_id"], "value": " "},
    )
    assert result.status_code == 422


def test_weather_requires_explicit_city_and_unknown_tool() -> None:
    assert client.get("/api/tools/weather").status_code == 422
    assert client.get("/api/tools/nope").status_code == 404
    assert client.get("/api/tools/calendar").status_code == 501


def test_weather_uses_city_timezone_and_daily_data(monkeypatch: pytest.MonkeyPatch) -> None:
    class MockResponse:
        def __init__(self, data: dict) -> None:
            self.data = data

        def raise_for_status(self) -> None:
            pass

        def json(self) -> dict:
            return self.data

    class MockClient:
        def __init__(self, timeout) -> None:
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, params):
            if "geocoding" in url:
                return MockResponse({"results": [{"name": "南宁", "country": "中国", "latitude": 22.8, "longitude": 108.3, "timezone": "Asia/Shanghai"}]})
            assert params["timezone"] == "Asia/Shanghai"
            return MockResponse({
                "timezone": "Asia/Shanghai",
                "daily": {"time": ["2026-12-07"], "weather_code": [61], "temperature_2m_max": [20], "temperature_2m_min": [14], "precipitation_probability_max": [70], "sunrise": ["06:30"], "sunset": ["18:00"]},
                "hourly": {"time": ["2026-12-07T09:00"], "temperature_2m": [17], "precipitation_probability": [50], "weather_code": [61]},
            })

    monkeypatch.setattr(weather.httpx, "Client", MockClient)
    result = client.get("/api/tools/weather", params={"city": "南宁"})
    assert result.status_code == 200
    data = result.json()["data"]
    assert data["available"] and data["timezone"] == "Asia/Shanghai"
    assert data["hourly"][0]["time"] == "09:00"
    assert data["precipitation_probability_max_pct"] == 70


def test_weather_network_timeout_degrades(monkeypatch: pytest.MonkeyPatch) -> None:
    class MockClient:
        def __init__(self, timeout) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, params):
            raise httpx.TimeoutException("late")

    monkeypatch.setattr(weather.httpx, "Client", MockClient)
    result = client.get("/api/tools/weather", params={"city": "南宁"})
    assert result.status_code == 200
    assert result.json()["data"]["available"] is False


def test_feedback_endpoint_persists_latest_by_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "feedback.jsonl"
    monkeypatch.setattr("agent.feedback.FEEDBACK_PATH", path)
    first = client.post("/api/feedback", json={"msg_id": "m1", "rating": "up"})
    second = client.post("/api/feedback", json={"msg_id": "m1", "rating": "down", "comment": "引用没说清楚"})
    assert first.status_code == second.status_code == 200
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1 and rows[0]["rating"] == "down" and rows[0]["comment"] == "引用没说清楚"


def test_feedback_rejects_invalid_payload() -> None:
    assert client.post("/api/feedback", json={"msg_id": "", "rating": "up"}).status_code == 422
    assert client.post("/api/feedback", json={"msg_id": "m", "rating": "meh"}).status_code == 422
