"""问答接口：JSON、SSE 事件顺序、取消与异常收尾（假模型 + TestClient）。"""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import agent.api as api
from agent.api.routers import ask
from test_qa_engine import ANSWER, FakeLLM, FakeService, search_call

client = TestClient(api.app)


@pytest.fixture
def env(monkeypatch):
    """注入假状态；返回可替换脚本的容器。"""
    data = {"llm": FakeLLM([[search_call()], ANSWER]), "service": FakeService(), "chunks": []}
    monkeypatch.setattr(api, "get_state", lambda: data)
    monkeypatch.setattr(ask, "_ASK_BUCKETS", {})
    return data


def sse_events(response):
    events, name = [], ""
    for line in response.iter_lines():
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            events.append((name, json.loads(line[6:])))
    return events


def test_json_response_fields(env):
    # 旧字段 profile / ablation 等被忽略，请求仍正常
    body = {"query": "补办校园卡多少钱", "profile": "smart", "ablation": "no_cite", "stream_mode": "sentence"}
    response = client.post("/api/ask", json=body)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {
        "msg_id", "route", "answer", "citations", "result_status", "confidence", "clarification", "followups",
        "guide", "problems", "model_calls", "model_attempts", "tool_trace", "timings_ms", "latency_ms",
    }
    assert data["route"] == "qa" and data["result_status"] == "answered"
    assert data["citations"][0]["idx"] == 1 and "20 元" in data["answer"]
    assert data["followups"] == ["丢失后如何挂失", "在哪里办理"]
    assert data["model_calls"] == 2 and data["tool_trace"][0]["tool"] == "search_policy"
    assert data["clarification"] is None and data["problems"] == []


def test_blocked_query_is_invalid(env):
    data = client.post("/api/ask", json={"query": "帮我代考"}).json()
    assert data["route"] == "invalid" and data["result_status"] == "refused"


def test_request_validation(env):
    assert client.post("/api/ask", json={"query": ""}).status_code == 422
    assert client.post("/api/ask", json={"query": "a" * 501}).status_code == 422
    turns = [{"role": "user", "content": "x"}] * 21
    assert client.post("/api/ask", json={"query": "q", "history": turns}).status_code == 422


def test_sse_order_and_cancel_status(env):
    with client.stream("POST", "/api/ask", json={"query": "补办校园卡多少钱", "stream": True}) as response:
        assert response.status_code == 200
        events = sse_events(response)
    names = [name for name, _ in events]
    assert names[0] == "meta" and names[-1] == "final" and names.count("final") == 1
    assert names.index("progress") < names.index("delta") < names.index("final")
    meta, final = events[0][1], events[-1][1]
    assert {"msg_id", "request_id", "cancel_token"} <= set(meta)
    assert final["msg_id"] == meta["msg_id"] and final["result_status"] == "answered"
    assert all(d["verified"] for name, d in events if name == "delta")

    done = client.post(f"/api/ask/{meta['request_id']}/cancel", json={"token": meta["cancel_token"]})
    assert done.status_code == 200 and done.json() == {"status": "finished"}
    bad = client.post(f"/api/ask/{meta['request_id']}/cancel", json={"token": "x" * 43})
    assert bad.status_code == 404
    assert client.post("/api/ask/unknown/cancel", json={"token": "x" * 43}).status_code == 404


def test_cancel_active_stream(env):
    streams = ask._streams(SimpleNamespace(app=client.app))
    with streams.track() as control:
        url = f"/api/ask/{control.request_id}/cancel"
        assert client.post(url, json={"token": control.token}).json() == {"status": "cancelling"}
        assert control.cancelled.is_set()
        control.finished = True
        assert client.post(url, json={"token": control.token}).json() == {"status": "finished"}


def test_model_failure_before_first_sentence(env):
    env["llm"] = FakeLLM([[("raise", RuntimeError("boom"))]])
    data = client.post("/api/ask", json={"query": "补办校园卡多少钱"})
    assert data.status_code == 200 and data.json()["result_status"] == "unavailable"
    env["llm"] = FakeLLM([[("raise", RuntimeError("boom"))]])
    with client.stream("POST", "/api/ask", json={"query": "补办校园卡多少钱", "stream": True}) as response:
        assert response.status_code == 200
        events = sse_events(response)
    assert events[-1][0] == "final" and events[-1][1]["result_status"] == "unavailable"
    assert "暂时不可用" in events[-1][1]["answer"]


def test_unexpected_exception_ends_with_final(env, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("意外")

    monkeypatch.setattr(ask, "run_qa", broken)
    with client.stream("POST", "/api/ask", json={"query": "补办校园卡", "stream": True}) as response:
        assert response.status_code == 200
        events = sse_events(response)
    assert [name for name, _ in events] == ["meta", "final"]
    assert events[-1][1]["result_status"] == "unavailable"
    plain = client.post("/api/ask", json={"query": "补办校园卡"})
    assert plain.status_code == 200 and plain.json()["result_status"] == "unavailable"
