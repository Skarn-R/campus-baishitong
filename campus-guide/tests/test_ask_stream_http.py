"""通过本地 Uvicorn 验证逐句时序和取消传播。"""
import asyncio
import json
import socket
import threading
import time

import httpx
import uvicorn

import agent.api as api
from agent.api import smart_runtime
from agent.llm import DeepSeekClient
from test_chat_modes import state


class DelayedModelStream(httpx.AsyncByteStream):
    def __init__(self, closed):
        self.closed = closed

    async def __aiter__(self):
        content = "<t1>补办校园卡须本人携带身份证原件到卡务中心办理[1]。"
        payload = {"choices": [{"delta": {"content": content}}]}
        yield f"data: {json.dumps(payload)}\n\n".encode()
        await asyncio.sleep(30)

    async def aclose(self):
        self.closed.set()


def test_verified_sentence_heartbeat_cancel_and_disconnect(state, monkeypatch):
    monkeypatch.setenv("SSE_HEARTBEAT_INTERVAL", "0.5")
    closed = threading.Event()
    def respond(request):
        if json.loads(request.content).get("stream"):
            return httpx.Response(200, stream=DelayedModelStream(closed))
        plan = {"tasks": [{"topic": "校园卡补办", "search_queries": ["补办校园卡"]}]}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(plan)}}]})

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(smart_runtime, "open_async_pool", lambda: httpx.AsyncClient(transport=transport))
    model = DeepSeekClient("test-key", "https://model.example/v1", "test-model")
    state["llm"] = model
    with socket.socket() as listener, httpx.Client(timeout=4, trust_env=False) as client:
        listener.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(api.app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 4
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert server.started
            body = {"query": "补办校园卡", "stream": True, "profile": "smart",
                    "progress": True, "stream_mode": "sentence"}
            for explicit_cancel in (True, False):
                closed.clear()
                with client.stream("POST", base + "/api/ask", json=body) as response:
                    response.raise_for_status()
                    iterator = response.iter_lines()
                    seen = []
                    for line in iterator:
                        if line.startswith("event: "):
                            event = line[7:]
                            seen.append(event)
                        elif line.startswith("data: "):
                            data = json.loads(line[6:])
                            if event == "meta":
                                meta = data
                            elif event == "delta":
                                assert data["seq"] == 1
                                assert data["citations"][0]["chunk_id"] == "card1"
                            elif event == "heartbeat":
                                break
                    assert "delta" in seen and "final" not in seen and not closed.is_set()
                    if explicit_cancel:
                        path = base + f"/api/ask/{meta['request_id']}/cancel"
                        assert client.post(path, json={"token": "x" * 40}).status_code == 404
                        assert client.post(path, json={"token": meta["cancel_token"]}).json() == {"status": "cancelling"}
                        assert "event: cancelled" in list(iterator)
                        assert client.post(path, json={"token": meta["cancel_token"]}).json() == {"status": "cancelling"}
                assert closed.wait(2)
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            model.close()
        assert not thread.is_alive()
