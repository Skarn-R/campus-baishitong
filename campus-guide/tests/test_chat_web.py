"""前端问答流解析与渲染辅助函数测试。"""
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))

import chat  # noqa: E402
from chat import STATUS_LABELS, chat_history  # noqa: E402
from chat_stream import ChatStream  # noqa: E402


def sse(*events):
    return "".join(f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n" for name, data in events)


def wire(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def drain(job):
    deadline = time.time() + 10
    while not job.poll():
        assert time.time() < deadline
        time.sleep(0.02)


CIT = {"idx": 1, "doc_title": "制度", "section_path": "第一章", "page": 2, "snippet": "原文", "source_url": "https://x"}
EVENTS = [
    ("meta", {"msg_id": "m1", "request_id": "r1", "cancel_token": "t" * 40}),
    ("progress", {"stage": "retrieve", "message": "正在检索"}),
    ("delta", {"seq": 1, "text": "第一句[1]。", "verified": True, "note": "", "citations": [CIT]}),
    ("delta", {"seq": 1, "text": "重复。", "verified": True, "note": "", "citations": []}),
    ("delta", {"seq": 2, "text": "第二句。", "verified": False, "note": "无出处", "citations": [CIT]}),
    ("heartbeat", {}),
]


def test_chat_history_truncates_and_skips_search(monkeypatch):
    monkeypatch.setattr(chat.config, "context_turns", lambda: 4)
    messages = []
    for i in range(8):
        messages.append({"role": "user", "content": f"问{i}", "mode": "ai"})
        messages.append({"role": "assistant", "content": {"mode": "ai", "answer": f"答{i}", "result_status": "answered"}})
    messages.insert(3, {"role": "user", "content": "检索词", "mode": "search"})
    messages.insert(4, {"role": "assistant", "content": {"mode": "search", "query": "检索词", "chunks": []}})
    history = chat_history(messages)
    assert [h["content"] for h in history][-2:] == ["问7", "答7"]
    assert len([h for h in history if h["role"] == "user"]) == 4
    assert history[0]["role"] == "user"
    assert all("检索" not in h["content"] for h in history)
    assert history[-1]["status"] == "answered"


def test_chat_history_char_budget(monkeypatch):
    monkeypatch.setattr(chat.config, "context_chars", lambda: 100)
    messages = [
        {"role": "user", "content": "旧" * 90, "mode": "ai"},
        {"role": "assistant", "content": {"answer": "答" * 90}},
        {"role": "user", "content": "新问", "mode": "ai"},
        {"role": "assistant", "content": {"answer": "新答"}},
    ]
    history = chat_history(messages)
    assert [h["content"] for h in history] == ["新问", "新答"]


def test_stream_accumulates_and_final(monkeypatch):
    seen = {}
    final = {"answer": "最终", "result_status": "answered", "citations": [CIT]}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, text=sse(*EVENTS, ("final", final)))

    wire(monkeypatch, handler)
    job = ChatStream("http://t", "问题", [{"role": "user", "content": "旧", "status": None}])
    drain(job)
    assert seen["body"]["stream"] is True and seen["body"]["history"][0]["content"] == "旧"
    assert job.answer == "第一句[1]。第二句。"
    assert list(job.citations) == [1]
    assert job.unverified == [{"text": "第二句。", "note": "无出处"}]
    assert job.stage == "正在检索" and job.msg_id == "m1"
    assert job.final == final


def test_partial_keeps_received_delta(monkeypatch):
    wire(monkeypatch, lambda request: httpx.Response(200, text=sse(*EVENTS, ("cancelled", {"detail": "已停止"}))))
    job = ChatStream("http://t", "问题", None)
    drain(job)
    result = job.partial("已停止回答。")
    assert job.final is None
    assert result["result_status"] == "interrupted"
    assert result["answer"] == "第一句[1]。第二句。"
    assert result["citations"][0]["idx"] == 1
    assert result["problems"] == [{"sentence": "第二句。", "reason": "无出处"}]


def test_partial_without_delta_uses_reason(monkeypatch):
    wire(monkeypatch, lambda request: httpx.Response(200, text=sse(("clarification", {"question": "哪个？", "options": ["甲"]}))))
    job = ChatStream("http://t", "问题", None)
    drain(job)
    result = job.partial("中断")
    assert result["answer"] == "中断" and result["clarification"]["options"] == ["甲"]


def test_status_labels():
    assert set(STATUS_LABELS) == {"answered", "partial", "clarify", "refused", "unavailable", "interrupted"}


def test_render_answer_smoke():
    from streamlit.testing.v1 import AppTest

    def page():
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path("web").resolve()))
        import streamlit as st
        from chat import render_answer
        result = {
            "answer": "正文[1]", "result_status": "partial", "citations": [
                {"idx": 1, "doc_title": "制度", "section_path": "第一章", "page": 2, "snippet": "原文", "source_url": "https://x"}],
            "problems": [{"sentence": "存疑句", "reason": "r"}],
            "clarification": {"question": "哪个？", "options": ["甲", "乙"]}, "followups": ["追问一"],
        }
        st.session_state["picked"] = render_answer(result, 3)

    at = AppTest.from_function(page, default_timeout=10).run()
    assert not at.exception
    assert at.session_state["picked"] is None
    assert {b.key for b in at.button} == {"clarify_3_0", "clarify_3_1", "followup_3_0"}
    at.button(key="clarify_3_1").click().run()
    assert at.session_state["picked"] == "乙"


def test_format_answer_single_and_adjacent_refs():
    from answer_text import format_answer
    assert format_answer("20元 [1]。") == "20元:gray[¹]。"
    assert format_answer("[1][2]") == ":gray[¹˒²]"
    assert format_answer("[1] [2]。") == ":gray[¹˒²]。"
    assert format_answer("[1,2]提交") == ":gray[¹˒²]提交"


def test_format_answer_two_digit_and_variant_refs():
    from answer_text import format_answer
    assert format_answer("[12]") == ":gray[¹²]"
    assert format_answer("[1][12]") == ":gray[¹˒¹²]"
    assert format_answer("办理需 20元 [citation：1]。") == "办理需 20元:gray[¹]。"
    assert format_answer("材料齐全[引用: 16]，并[1,2]提交。") == "材料齐全:gray[¹⁶]，并:gray[¹˒²]提交。"
    assert format_answer("见【1】和[Ref 2]。") == "见:gray[¹]和:gray[²]。"


def test_format_answer_keeps_table_and_links():
    from answer_text import format_answer
    table = "| 项目 | 要求 |\n| --- | --- |\n| 补办 | 需本人到场[1] |"
    assert format_answer(table) == "| 项目 | 要求 |\n| --- | --- |\n| 补办 | 需本人到场:gray[¹] |"
    assert format_answer("[资料](https://x)【追问】") == "[资料](https://x)【追问】"
    assert format_answer("20元 。") == "20元。"


def test_render_answer_hides_problem_notes():
    from streamlit.testing.v1 import AppTest

    def page():
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path("web").resolve()))
        import streamlit as st
        from chat import render_answer
        result = {
            "answer": "正文[citation：1]。存疑句[2]。", "result_status": "partial", "citations": [],
            "problems": [{"sentence": "存疑句[2]。", "reason": "r"}], "clarification": None, "followups": [],
        }
        st.session_state["picked"] = render_answer(result, 2)

    at = AppTest.from_function(page, default_timeout=10).run()
    assert not at.exception
    texts = " ".join(m.value for m in at.markdown)
    assert "正文:gray[¹]。存疑句:gray[²]。" in texts
    assert "请核对原文" not in texts and "[citation" not in texts
def test_render_clarify_question_shown_once():
    from streamlit.testing.v1 import AppTest

    def page():
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path("web").resolve()))
        import streamlit as st
        from chat import render_answer
        result = {"answer": "请问是哪个校区？", "result_status": "clarify", "citations": [], "problems": [],
                  "clarification": {"question": "请问是哪个校区？", "options": ["东校区", "西校区"]}, "followups": []}
        st.session_state["picked"] = render_answer(result, 1)

    at = AppTest.from_function(page, default_timeout=10).run()
    assert not at.exception
    assert [m.value for m in at.markdown].count("请问是哪个校区？") == 1
    at.button(key="clarify_1_0").click().run()
    assert at.session_state["picked"] == "东校区"
