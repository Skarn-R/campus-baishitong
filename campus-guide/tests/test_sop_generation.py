"""向导生成：构造 GuideSpec 交给问答引擎，输出格式与 /api/ask 一致。"""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

import agent.api as api
from agent.api.routers import ask
from test_qa_engine import FakeLLM, FakeService

client = TestClient(api.app)
GUIDE_ANSWER = [("text", "补办校园卡需要缴纳 20 元工本费[1]。\n"), ("text", "办理时间为工作日[1]。")]


@pytest.fixture
def state(monkeypatch, guide_catalog):
    data = {"llm": FakeLLM([GUIDE_ANSWER]), "service": FakeService(), "chunks": []}
    monkeypatch.setattr(api, "get_state", lambda: data)
    monkeypatch.setattr(ask, "_ASK_BUCKETS", {})
    return data


def _ready():
    start = client.post("/api/sop/start", json={"matter_id": "campus_card"}).json()
    path = "/api/sop/" + start["session_id"]
    headers = {"X-Guide-Token": start["session_token"]}
    step = client.post(path + "/step", headers=headers, json={
        "value": "已挂失", "revision": 0, "session_id": start["session_id"], "step_id": start["current_slot"],
    }).json()
    return path, headers, step


def _finals(response):
    return [json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")]


def test_guide_one_generation_and_replay(state):
    path, headers, step = _ready()
    body = {"generation_id": step["generation_id"]}
    assert client.post(path + "/generate", json=body).status_code == 404
    response = client.post(path + "/generate", headers=headers, json=body)
    assert "event: delta" in response.text and "event: final" in response.text
    final = _finals(response)[-1]
    assert final["model_calls"] == len(state["llm"].messages_seen) == 1
    assert final["citations"][0]["chunk_id"] == "c1" and final["result_status"] == "answered"
    assert "已挂失" in state["llm"].messages_seen[0][0]["content"]
    assert client.get(path, headers=headers).json()["status"] == "completed"
    assert client.post(path + "/generate", headers=headers, json=body).status_code == 409
    assert len(state["llm"].messages_seen) == 1


def test_guide_no_evidence_then_model_unavailable(state):
    state["llm"] = FakeLLM([[("text", "这个我暂时没查到相关规定。")]])
    state["service"].hits = []
    path, headers, step = _ready()
    response = client.post(path + "/generate", headers=headers, json={"generation_id": step["generation_id"]})
    assert _finals(response)[-1]["result_status"] == "refused"
    next_step = client.post(path + "/step", headers=headers, json={
        "session_id": step["session_id"], "revision": step["revision"], "action": "regenerate",
    }).json()
    assert next_step["generation_id"] != step["generation_id"]
    state["llm"] = None
    response = client.post(path + "/generate", headers=headers, json={"generation_id": next_step["generation_id"]})
    assert _finals(response)[-1]["result_status"] == "unavailable"
    assert client.get(path, headers=headers).json()["slots"] == step["slots"]


class BlockingLLM:
    supports_tools = True

    def __init__(self, started):
        self.started = started

    async def chat_tools_async(self, pool, messages, tools, tool_choice, **_):
        self.started.set()
        await asyncio.sleep(5)
        yield "text", "补办校园卡须本人携带身份证原件到卡务中心办理[1]。"


def test_remove_matter_interrupts_generation(state):
    from agent.api.routers.sop import session_store

    path, headers, step = _ready()
    started = Event()
    state["llm"] = BlockingLLM(started)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, path + "/generate", headers=headers,
                             json={"generation_id": step["generation_id"]})
        assert started.wait(5)
        with session_store.lock:
            session_store.remove_matter("campus_card")
        assert "event: delta" not in future.result(timeout=10).text
    assert client.get(path, headers=headers).status_code == 404
