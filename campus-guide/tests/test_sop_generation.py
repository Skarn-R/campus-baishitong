import json

from test_chat_modes import client, state, model


def _ready():
    start = client.post("/api/sop/start", json={"matter_id": "campus_card"}).json()
    path = "/api/sop/" + start["session_id"]
    headers = {"X-Guide-Token": start["session_token"]}
    step = client.post(path + "/step", headers=headers, json={
        "value": "已挂失", "revision": 0, "session_id": start["session_id"], "step_id": start["current_slot"],
    }).json()
    return path, headers, step


def test_guide_one_generation_and_replay(model):
    model.lines = model.lines[:2]
    path, headers, step = _ready()
    body = {"generation_id": step["generation_id"]}
    assert client.post(path + "/generate", json=body).status_code == 404
    response = client.post(path + "/generate", headers=headers, json=body)
    assert "event: delta" in response.text and "event: final" in response.text
    final = json.loads([line[6:] for line in response.iter_lines() if line.startswith("data: ")][-1])
    assert final["model_calls"] == len(model.calls) == 1
    assert final["citations"][0]["chunk_id"] == "card1"
    assert not final["sections"][0]["guide_available"]
    assert "已挂失" in model.calls[0][1]["content"]
    assert client.get(path, headers=headers).json()["status"] == "completed"
    assert client.post(path + "/generate", headers=headers, json=body).status_code == 409
    assert len(model.calls) == 1


def test_guide_no_evidence_no_planner(model, state):
    path, headers, step = _ready()
    state["service"].search = lambda *a, **kw: []
    response = client.post(path + "/generate", headers=headers, json={"generation_id": step["generation_id"]})
    assert "refused" in response.text and not model.calls
    next_step = client.post(path + "/step", headers=headers, json={
        "session_id": step["session_id"], "revision": step["revision"], "action": "regenerate",
    }).json()
    assert next_step["generation_id"] != step["generation_id"]
    state["llm"] = None
    response = client.post(path + "/generate", headers=headers, json={"generation_id": next_step["generation_id"]})
    assert "unavailable" in response.text
    assert client.get(path, headers=headers).json()["slots"] == step["slots"]


def test_remove_matter_interrupts_generation(model):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from agent.api.routers.sop import session_store

    path, headers, step = _ready()
    started, release = Event(), Event()

    def delayed(messages, temperature):
        started.set()
        release.wait(5)
        yield "<t1>补办校园卡须本人携带身份证原件到卡务中心办理[1]。"

    model.chat_stream = delayed
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, path + "/generate", headers=headers,
                             json={"generation_id": step["generation_id"]})
        try:
            assert started.wait(5)
            with session_store.lock:
                session_store.remove_matter("campus_card")
        finally:
            release.set()
        assert "event: delta" not in future.result(timeout=10).text
    assert client.get(path, headers=headers).status_code == 404
