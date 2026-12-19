# -*- coding: utf-8 -*-
"""工具调用式问答引擎：脚本化假模型驱动，不依赖网络和全局状态。"""
from __future__ import annotations

import asyncio
import json

import pytest

import config
from agent.llm import ToolCall, ToolsUnsupported
from agent.qa.engine import GuideSpec, QAInput, run_qa

TEXT = "补办校园卡需要缴纳 20 元工本费，办理时间为工作日。"


def hit(n=1, text=TEXT):
    return {"chunk_id": f"c{n}", "doc_id": "d1", "doc_title": "校园卡管理办法", "section_path": "第三章",
            "text": text, "score": 100.0, "source_url": None}


class FakeService:
    def __init__(self, hits=None, valid=None):
        self.hits = [hit()] if hits is None else hits
        self.valid = valid  # None 表示全部有效
        self.queries: list[str] = []

    def search(self, query, top_k=8, **_):
        self.queries.append(query)
        return list(self.hits)

    def live(self, ids):
        return set(ids) if self.valid is None else set(ids) & set(self.valid)


class FakeLLM:
    supports_tools = True

    def __init__(self, script):
        self.script = list(script)
        self.tools_seen: list = []
        self.messages_seen: list = []

    async def chat_tools_async(self, pool, messages, tools, tool_choice, **_):
        self.tools_seen.append(tools)
        self.messages_seen.append([dict(m) for m in messages])
        step = self.script.pop(0)
        for event in step:
            if event[0] == "raise":
                raise event[1]
            yield event


class FakeRuntime:
    pool = None

    async def run_local(self, deadline, func, *args, **kwargs):
        return func(*args, **kwargs)


class FakeSop:
    def list_matters(self):
        return [{"id": "m1", "name": "补办校园卡"}]


def call(name, **args):
    return ("tool_calls", [ToolCall("t1", name, json.dumps(args, ensure_ascii=False))])


def search_call():
    return call("search_policy", query="补办校园卡")


def run(script, query="补办校园卡多少钱", *, service=None, history=None, guide=None, llm=None):
    llm = llm or FakeLLM(script)
    service = service or FakeService()
    state = {"llm": llm, "service": service, "chunks": []}
    inp = QAInput(query, history or [], guide)

    async def go():
        return [e async for e in run_qa(inp, FakeRuntime(), msg_id="m", state=state, sop=FakeSop())]

    events = asyncio.run(go())
    return events, events[-1][1], llm


def deltas(events):
    return [e[1] for e in events if e[0] == "delta"]


ANSWER = [("text", "补办校园卡需要缴纳 20 元工本费[1]。"), ("text", "办理时间为工作日[1]。\n"),
          ("text", "【追问】丢失后如何挂失｜在哪里办理\n【向导】m1")]


def test_search_then_answer():
    events, final, llm = run([[("text", "我来为您查询"), search_call()], ANSWER])
    assert final.result_status == "answered" and final.model_calls == 2
    assert "我来为您查询" not in final.answer
    ds = deltas(events)
    assert len(ds) == 2 and all(d["verified"] for d in ds)
    assert ds[0]["citations"][0]["idx"] == 1
    assert [c["idx"] for c in final.citations] == [1]
    assert final.followups == ["丢失后如何挂失", "在哪里办理"]
    assert final.guide == {"matter_id": "m1", "name": "补办校园卡"}
    assert final.confidence["level"] == "high"
    assert final.tool_trace[0]["tool"] == "search_policy"
    assert any(e[0] == "progress" and "正在检索：补办校园卡" in e[1]["message"] for e in events)


def test_number_mismatch_kept_and_partial():
    events, final, _ = run([[search_call()], [("text", "补办校园卡需要缴纳 50 元工本费[1]。")]])
    d = deltas(events)[0]
    assert d["verified"] is False and d["note"]
    assert "50 元" in final.answer
    assert final.result_status == "partial" and final.problems


def test_last_call_has_no_tools():
    loop = [[call("search_policy", query=f"q{i}")] for i in range(3)]
    events, final, llm = run(loop + [ANSWER])
    assert final.model_calls == 4
    assert llm.tools_seen[-1] is None and all(t for t in llm.tools_seen[:3])
    assert llm.messages_seen[-1][-1]["role"] == "system"
    assert final.result_status == "answered"


def test_ask_user_and_streak():
    events, final, llm = run([[call("ask_user", question="你是哪个校区？", options=["东校区", "西校区"])]])
    assert final.result_status == "clarify" and final.model_calls == 1
    assert ("clarification", {"question": "你是哪个校区？", "options": ["东校区", "西校区"]}) in events
    assert final.followups == ["东校区", "西校区"]
    assert any(t["function"]["name"] == "ask_user" for t in llm.tools_seen[0])

    history = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "q?", "status": "clarify"},
               {"role": "user", "content": "b"}, {"role": "assistant", "content": "q2?", "status": "clarify"}]
    _, _, llm = run([[search_call()], ANSWER], history=history)
    assert all(t["function"]["name"] != "ask_user" for t in llm.tools_seen[0])
    assert "不要追问" in llm.messages_seen[0][0]["content"]


def test_history_in_messages_without_refs():
    history = [{"role": "user", "content": "研究生奖学金怎么申请"},
               {"role": "assistant", "content": "需要提交申请表[1]。\n【追问】还有什么"}]
    _, _, llm = run([[search_call()], ANSWER], history=history)
    msgs = llm.messages_seen[0]
    assert any(m["role"] == "assistant" and m["content"] == "需要提交申请表。" for m in msgs)
    assert msgs[-1] == {"role": "user", "content": "补办校园卡多少钱"}


def test_failure_before_and_after_delta():
    _, final, _ = run([[("raise", RuntimeError("boom"))]])
    assert final.result_status == "unavailable" and "暂时不可用" in final.answer

    script = [[search_call()], [("text", "补办校园卡需要缴纳 20 元工本费[1]。\n"), ("raise", RuntimeError("x"))]]
    events, final, _ = run(script)
    assert final.result_status == "interrupted"
    assert "20 元" in final.answer and final.citations


def test_live_stale_chunk():
    _, final, _ = run([[search_call()], ANSWER], service=FakeService(valid=[]))
    assert final.result_status == "partial"
    assert any(p["reason"] == "资料已变更" for p in final.problems)


def test_tools_unsupported_falls_back_to_pre_search():
    svc = FakeService()
    events, final, llm = run([[("raise", ToolsUnsupported("no"))], ANSWER], service=svc)
    assert final.result_status == "answered" and svc.queries == ["补办校园卡多少钱"]
    assert llm.tools_seen[1] is None
    assert any(m["role"] == "user" and m["content"].startswith("资料：") for m in llm.messages_seen[1])


def test_guide_mode():
    guide = GuideSpec("m1", "补办校园卡", "补办", ["校园卡 挂失", "校园卡 费用", "第三"], {"身份": "本科生"})
    svc = FakeService()
    events, final, llm = run([ANSWER], service=svc, guide=guide)
    names = [t["function"]["name"] for t in llm.tools_seen[0]]
    assert names == ["read_document"]
    system = llm.messages_seen[0][0]["content"]
    assert "办理条件" in system and "本科生" in system and "办理指南" in system
    assert svc.queries == ["补办校园卡 补办", "校园卡 挂失", "校园卡 费用"]
    assert final.model_calls == 1 and final.result_status == "answered"


def test_blocked_query_invalid():
    events, final, llm = run([], query="帮我代考")
    assert final.route == "invalid" and final.result_status == "refused" and final.model_calls == 0


def test_chitchat_no_search():
    svc = FakeService()
    events, final, _ = run([[("text", "你好，我是校园百事通，有什么可以帮你？")]], query="你好", service=svc)
    assert final.result_status == "answered" and final.confidence["level"] == "low"
    assert not svc.queries and final.citations == [] and final.model_calls == 1


def test_no_llm_unavailable():
    async def go():
        return [e async for e in run_qa(QAInput("你好"), FakeRuntime(), msg_id="m",
                                        state={"llm": None, "service": FakeService()}, sop=FakeSop())]
    final = asyncio.run(go())[-1][1]
    assert final.result_status == "unavailable"
    assert final.to_dict()["msg_id"] == "m"


# ---- 审查问题回归 ----
def test_long_preamble_with_search_is_not_answer():
    """134 字前导语 + search 调用：工具必须执行，前导语不进入答案。"""
    preamble = "我先帮你查一下相关的制度规定，" * 9  # 134 字
    assert len(preamble) >= 134
    svc = FakeService()
    events, final, _ = run([[("text", preamble), search_call()], ANSWER], service=svc)
    assert svc.queries == ["补办校园卡"]
    assert "我先帮你查" not in final.answer
    assert final.result_status == "answered" and final.citations


def test_long_text_without_tool_calls_is_answer_at_end():
    text = "你好，我是校园百事通。" * 15
    events, final, _ = run([[("text", text)]], query="你好")
    assert final.answer == text.strip() and final.model_calls == 1


def test_deadline_passed_at_end_does_not_raise(monkeypatch):
    """流式输出结束时截止时间已过：保留已推送句子，不抛 TimeoutError。"""
    import time

    monkeypatch.setenv("QA_TOTAL_TIMEOUT", "1")
    monkeypatch.setenv("QA_FORCE_ANSWER_SECONDS", "0")

    class SlowLLM(FakeLLM):
        async def chat_tools_async(self, pool, messages, tools, tool_choice, **kw):
            step = self.script.pop(0)
            for event in step:
                yield event
            if tools is not None and not step:
                return
            if any(e[0] == "text" for e in step):
                time.sleep(1.1)

    events, final, _ = run([], llm=SlowLLM([[search_call()], ANSWER]))
    assert final.result_status in {"answered", "partial", "interrupted"}
    assert "20 元" in final.answer and deltas(events)
    assert final.confidence["reason"]


def test_run_local_timeout_after_delta_keeps_sentences():
    class TimeoutRuntime(FakeRuntime):
        async def run_local(self, deadline, func, *args, **kwargs):
            if func.__name__ == "live":
                raise TimeoutError("超时")
            return func(*args, **kwargs)

    llm = FakeLLM([[search_call()], ANSWER])
    state = {"llm": llm, "service": FakeService(), "chunks": []}

    async def go():
        return [e async for e in run_qa(QAInput("补办校园卡多少钱"), TimeoutRuntime(), msg_id="m",
                                         state=state, sop=FakeSop())]

    final = asyncio.run(go())[-1][1]
    assert "20 元" in final.answer and final.confidence["reason"] == "未完成出处复核"


def test_pre_search_timeout_is_unavailable_not_exception():
    class TimeoutRuntime(FakeRuntime):
        async def run_local(self, deadline, func, *args, **kwargs):
            raise TimeoutError("超时")

    llm = FakeLLM([[("raise", ToolsUnsupported("no"))]])
    state = {"llm": llm, "service": FakeService(), "chunks": []}

    async def go():
        return [e async for e in run_qa(QAInput("补办校园卡多少钱"), TimeoutRuntime(), msg_id="m",
                                         state=state, sop=FakeSop())]

    final = asyncio.run(go())[-1][1]
    assert final.result_status == "unavailable"


def test_blocked_history_not_sent_to_model():
    history = [{"role": "user", "content": "我的密码是abc12345"},
               {"role": "assistant", "content": "这个我不能帮你处理，请换一个校园事务相关的问题。"},
               {"role": "user", "content": "校园卡怎么办"},
               {"role": "assistant", "content": "请到服务大厅。"}]
    _, _, llm = run([[("text", "好的。")]], query="你好", history=history)
    sent = json.dumps(llm.messages_seen[0], ensure_ascii=False)
    assert "abc12345" not in sent and "不能帮你处理" not in sent and "校园卡怎么办" in sent


def test_early_stream_only_after_evidence():
    """已检索且出现引用编号时才提前推送：第二轮在流结束前已有 delta。"""
    events, final, _ = run([[search_call()], ANSWER])
    assert final.result_status == "answered" and len(deltas(events)) == 2
