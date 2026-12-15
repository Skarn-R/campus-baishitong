"""通过 Streamlit 入口操作页面，HTTP 在本地转交实际路由。"""
import asyncio
import json
from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest

from test_chat_modes import CARD, QUESTION, client, model, state


def wire_http(monkeypatch, handle, async_handle=None):
    sync_client = httpx.Client
    async_client = httpx.AsyncClient

    async def default_handler(request):
        return await asyncio.to_thread(handle, request)

    monkeypatch.setattr(httpx, "Client", lambda **kw: sync_client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(
        transport=httpx.MockTransport(async_handle or default_handler), **kw,
    ))


def page_test():
    return AppTest.from_file(str(Path("web/app.py").resolve()), default_timeout=12).run()


def finish_stream(page):
    job = page.session_state["chat_stream"]
    assert job._done.wait(4)
    page.run()


def test_structured_list_replay(monkeypatch, model, state):
    from retrieval.expansion import Reader
    from test_reading import documents

    rows = documents()
    state["service"].reader = Reader(rows)
    state["service"].search = lambda *a, **kw: [dict(rows[1], score=1.0)]
    model.plan = [{"topic": "站点开放时间", "intent": "enumeration",
                   "search_queries": ["站点开放时间"], "requested_fields": ["time"]}]

    def handle(request):
        body = json.loads(request.content) if request.content else None
        result = client.request(request.method, request.url.path, json=body)
        return httpx.Response(result.status_code, content=result.content, headers=result.headers)

    wire_http(monkeypatch, handle)
    page = page_test()
    page.chat_input[0].set_value("有哪些站点及开放时间").run()
    finish_stream(page)
    assert not page.exception and len(page.table[0].value) == 3
    source = next(s for s in page.selectbox if s.label == "定位出处")
    source.set_value(3).run()
    assert any(b.label == "核对出处 [3]" for b in page.button)
    assert len(model.calls) == 1


def test_dual_mode_and_guide(monkeypatch, model):
    requests = []

    def handle(request):
        body = json.loads(request.content) if request.content else None
        requests.append((request.url.path, body))
        result = client.request(request.method, request.url.path, json=body,
                                headers={"X-Guide-Token": request.headers.get("X-Guide-Token", "")})
        return httpx.Response(result.status_code, content=result.content, headers=result.headers)

    wire_http(monkeypatch, handle)
    page = page_test()
    assert not page.exception
    page.radio(key="mode_choice").set_value("search").run()
    page.chat_input[0].set_value(QUESTION).run()
    assert not model.calls and not page.exception
    page.button(key="compare_1").click().run()
    finish_stream(page)
    assert not page.exception
    assert len(model.calls) == 2
    assert page.session_state["messages"][-1]["content"]["result_status"] == "partial"
    page.button(key="guide_3_t1").click().run()
    assert page.session_state["guide_state"]["matter_id"] == "campus_card"
    assert page.session_state["page"] == "办事向导"
    assert not page.exception
    model.lines = model.lines[:2]
    next(item for item in page.text_input if item.label == "reported_lost").set_value("已挂失").run()
    next(b for b in page.button if b.label == "提交并生成办理指南").click().run()
    assert page.session_state["guide_stream"]._done.wait(5)
    page.run()
    assert not page.exception
    assert page.session_state["guide_result"]["citations"][0]["chunk_id"] == "card1"
    assert len(model.calls) == 3
    assert any(b.label == "导出办理指南" for b in page.get("download_button"))
    page.run()
    assert len(model.calls) == 3
    next(b for b in page.button if b.label == "修改信息").click().run()
    assert page.session_state["guide_state"]["status"] == "active"
    page.button(key="nav_对话").click().run()
    assert len(page.session_state["messages"]) == 4
    page.chat_input[0].set_value("那个要多久").run()
    finish_stream(page)
    payload = [body for path, body in requests if path == "/api/ask"][-1]
    assert len(payload["context"]["recent_turns"]) == 1
    next(b for b in page.sidebar.button if "新对话" in b.label).click().run()
    assert not page.session_state["messages"]
    assert not page.exception


def test_switch_keeps_verified_answer_and_cancels_old_request(monkeypatch, state):
    from threading import Event

    ready, cancelled, closed = Event(), Event(), Event()
    searches = []

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for event, payload in (
                ("meta", {"request_id": "sample", "cancel_token": "test-token"}),
                ("tasks", {"tasks": [{"task_id": "t1", "topic": "补卡"}]}),
                ("delta", {"seq": 1, "task_id": "t1", "text": "已核验句子[1]。",
                           "citations": [dict(CARD, idx=1, snippet=CARD["text"])]}),
            ):
                yield f"event: {event}\ndata: {json.dumps(payload)}\n\n".encode()
            ready.set()
            await asyncio.sleep(30)

        async def aclose(self):
            closed.set()

    def handle(request):
        path = request.url.path
        if path == "/api/search":
            searches.append(json.loads(request.content)["query"])
        result = client.request(request.method, path, content=request.content)
        return httpx.Response(result.status_code, content=result.content, headers=result.headers)

    async def async_handle(request):
        if request.url.path.endswith("/cancel"):
            assert json.loads(request.content)["token"] == "test-token"
            cancelled.set()
            return httpx.Response(200, json={"status": "cancelling"})
        return httpx.Response(200, stream=Stream())

    wire_http(monkeypatch, handle, async_handle)
    page = page_test()
    page.chat_input[0].set_value("补办校园卡").run()
    assert ready.wait(4)
    page.run()
    page.button(key="switch_chat_stream").click().run()
    assert cancelled.wait(4) and closed.wait(4)
    messages = page.session_state["messages"]
    assert messages[1]["content"]["sections"][0]["answer"] == "已核验句子[1]。"
    assert messages[1]["content"]["citations"][0]["idx"] == 1
    assert messages[-1]["content"]["mode"] == "search"
    assert searches == ["补办校园卡"] and not page.exception
