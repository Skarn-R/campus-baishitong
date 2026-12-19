"""通过 Streamlit 入口驱动对话页，HTTP 用 MockTransport 替换。"""
import asyncio
import json
from pathlib import Path

import httpx
from streamlit.testing.v1 import AppTest

CITATION = {"idx": 1, "doc_title": "校园卡管理办法", "section_path": "第三条", "page": 2,
            "snippet": "补办校园卡需本人携带证件。", "chunk_id": "card1"}
FINAL = {
    "msg_id": "m1", "answer": "补办校园卡需本人携带证件[1]。", "citations": [CITATION],
    "result_status": "answered", "confidence": {"level": "high", "reason": ""},
    "clarification": None, "followups": ["补办要多久"],
    "guide": {"matter_id": "campus_card", "name": "补办校园卡"}, "problems": [], "latency_ms": 5,
}


def sse(*events):
    return "".join(f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                   for name, data in events).encode()


def wire_http(monkeypatch, asks, searches=None, final=FINAL):
    """asks 记录 /api/ask 请求体；其余同步请求返回最小可用响应。"""
    def handle(request):
        body = json.loads(request.content) if request.content else None
        if request.url.path == "/api/search":
            if searches is not None:
                searches.append(body)
            return httpx.Response(200, json={"chunks": [{
                "doc_title": "校园卡管理办法", "text": "原文", "score": 1.0, "section_path": "第三条"}]})
        if request.url.path == "/api/matters":
            return httpx.Response(200, json={"matters": []})
        return httpx.Response(404, json={"detail": "none"})

    async def ask(request):
        asks.append(json.loads(request.content))
        final_data = dict(final, msg_id=f"m{len(asks)}")
        return httpx.Response(200, content=sse(
            ("meta", {"request_id": "r1", "cancel_token": "t", "msg_id": final_data["msg_id"]}),
            ("delta", {"seq": 1, "text": final["answer"], "citations": final["citations"]}),
            ("final", final_data),
        ))

    sync_client, async_client = httpx.Client, httpx.AsyncClient
    monkeypatch.setattr(httpx, "Client", lambda **kw: sync_client(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: async_client(
        transport=httpx.MockTransport(ask), **kw))


def page_test():
    return AppTest.from_file(str(Path("web/app.py").resolve()), default_timeout=12).run()


def finish_stream(page):
    job = page.session_state["chat_stream"]
    assert job._done.wait(4)
    page.run()


def ask(page, text):
    page.chat_input[0].set_value(text).run()
    finish_stream(page)


def labels(page):
    return [b.label for b in page.button]


def test_smart_answer_replay(monkeypatch):
    asks = []
    wire_http(monkeypatch, asks)
    page = page_test()
    ask(page, "怎么补办校园卡")
    assert not page.exception
    assert asks[0]["query"] == "怎么补办校园卡" and asks[0]["history"] == []
    message = page.session_state["messages"][-1]["content"]
    assert message["mode"] == "ai" and message["query"] == "怎么补办校园卡"
    assert any("补办校园卡需本人携带证件" in m.value for m in page.markdown)
    assert any(c.value == "有依据" for c in page.caption)
    assert any("参考来源（1）" in e.label for e in page.expander)
    assert "进入补办校园卡向导" in labels(page)
    assert "补办要多久" in labels(page)


def test_search_message_not_in_history(monkeypatch):
    asks, searches = [], []
    wire_http(monkeypatch, asks, searches)
    page = page_test()
    page.radio(key="mode_choice").set_value("search").run()
    page.chat_input[0].set_value("校园卡").run()
    assert searches and not asks and not page.exception
    page.radio(key="mode_choice").set_value("ai").run()
    ask(page, "怎么补办")
    assert asks[0]["history"] == []
    ask(page, "那要多久")
    assert asks[1]["history"] == [
        {"role": "user", "content": "怎么补办", "status": None},
        {"role": "assistant", "content": FINAL["answer"], "status": "answered"},
    ]


def test_followup_button_submits_next_question(monkeypatch):
    asks = []
    wire_http(monkeypatch, asks)
    page = page_test()
    ask(page, "怎么补办校园卡")
    page.button(key="followup_1_0").click().run()
    finish_stream(page)
    assert not page.exception
    assert asks[-1]["query"] == "补办要多久"
    assert [m["content"] for m in page.session_state["messages"] if m["role"] == "user"] == [
        "怎么补办校园卡", "补办要多久"]
    assert asks[-1]["history"][0]["content"] == "怎么补办校园卡"


def test_mode_switch_replays_each_mode(monkeypatch):
    asks, searches = [], []
    wire_http(monkeypatch, asks, searches)
    page = page_test()
    ask(page, "怎么补办校园卡")
    page.radio(key="mode_choice").set_value("search").run()
    page.chat_input[0].set_value("校园卡").run()
    assert not page.exception and len(searches) == 1
    messages = page.session_state["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user", "assistant"]
    assert messages[1]["content"]["mode"] == "ai" and messages[3]["content"]["mode"] == "search"
    assert any("补办校园卡需本人携带证件" in m.value for m in page.markdown)
    assert any("资料检索 · 1 份相关文档" in s.value for s in page.subheader)
    assert "使用资料检索查看原问题" in labels(page) and "使用AI 智能问答查看原问题" in labels(page)


def test_unavailable_shows_switch_hint(monkeypatch):
    asks = []
    final = dict(FINAL, result_status="unavailable", answer="", citations=[], followups=[], guide=None,
                 confidence={"level": "low", "reason": "模型暂不可用"})
    wire_http(monkeypatch, asks, final=final)
    page = page_test()
    ask(page, "怎么补办")
    assert not page.exception
    assert any("模型暂不可用" in w.value for w in page.warning)
    assert any("资料检索" in c.value for c in page.caption)
    assert any(c.value == "服务不可用" for c in page.caption)
