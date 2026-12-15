"""双模式接口兼容性与回归测试。"""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import agent.api as api
from agent.api.common import sop_engine
from agent.api.routers import ask, search
from agent.evidence import retrieve_task
from agent.generate import AnswerGenerator
from agent.query_planner import build_plan, local_task, needs_planning
from agent.router import IntentRouter
from retrieval.cite import verify_citations

client = TestClient(api.app)
CARD = {
    "chunk_id": "card1", "doc_id": "card", "doc_title": "校园卡管理办法",
    "text": "补办校园卡须本人携带身份证原件到卡务中心办理。",
    "section_path": "补办", "source_url": None, "page": None, "score": 0.9,
}


@pytest.fixture
def state(monkeypatch, tmp_path, guide_catalog):
    service = SimpleNamespace(search=lambda *a, **kw: [CARD], verify=verify_citations)
    data = {"service": service, "router": IntentRouter(), "llm": None,
            "generator": AnswerGenerator(None, tmp_path / "default.txt"), "chunks": [CARD]}
    monkeypatch.setattr(api, "get_state", lambda: data)
    monkeypatch.setattr(search, "get_state", lambda: data)
    monkeypatch.setattr(ask, "_ASK_BUCKETS", {})
    return data


def test_search_and_legacy_without_model(state):
    payload = {"query": "补办校园卡"}
    assert client.post("/api/search", json=payload).json() == {"chunks": [CARD]}
    body = client.post("/api/ask", json=payload).json()
    assert body["generation_source"] == "extractive"
    assert body["citations"][0]["chunk_id"] == "card1"


def test_search_uses_config_without_model(state, monkeypatch):
    calls = []
    monkeypatch.setenv("TOP_K", "7")
    state["service"].search = lambda query, top_k, filters: calls.append(top_k) or []
    for extra in ({}, {"top_k": 3}):
        result = client.post("/api/search", json={"query": "报销", **extra})
        assert result.json() == {"chunks": []}
    assert calls == [7, 3]


def test_planner_and_evidence_limits(state, monkeypatch):
    engine = sop_engine()
    assert needs_planning("我要补办校园卡，并且申请缓考以及咨询报销", engine)
    assert not needs_planning("补办校园卡", engine)
    assert local_task("我想报销", engine).need_clarification
    cost = retrieve_task(local_task("补办校园卡多少钱", engine), state["service"])
    assert cost.missing_amount and not cost.hits
    llm = SimpleNamespace(chat=lambda *args: '{"tasks":[{"topic":"补卡","search_queries":["补办校园卡"],"matter_id":"missing"}]}')
    with pytest.raises(ValueError, match="未知事项"):
        build_plan(llm, "补卡", engine, {})


class FakeModel:
    def __init__(self):
        self.calls = []
        self.plan = [
            {"topic": "校园卡补办", "matter_id": "campus_card", "search_queries": ["补办校园卡"]},
            {"topic": "缓考申请", "matter_id": "exam_deferment", "search_queries": ["申请缓考"]},
            {"topic": "报销咨询", "search_queries": ["报销"], "need_clarification": True},
        ]
        self.lines = ["<t", "1>补办校园卡须本人携带身份证原件到卡务中心办理[1]。\n",
                      "<t2>因病申请缓考须附医院诊断证明[2]。"]
        self.delay = 0.0

    def chat(self, messages, temperature):
        self.calls.append(messages)
        question = json.loads(messages[1]["content"])["question"]
        if question.startswith("补办校园卡") and "和申请" not in question:
            return json.dumps({"tasks": [{"topic": "校园卡补办", "matter_id": "campus_card",
                                          "search_queries": ["补办校园卡"]}]})
        if question == "我想报销":
            return json.dumps({"tasks": [self.plan[-1]]})
        return json.dumps({"tasks": self.plan})

    def chat_stream(self, messages, temperature):
        import time
        self.calls.append(messages)
        for line in self.lines:
            if self.delay:
                time.sleep(self.delay)
            if isinstance(line, Exception):
                raise line
            yield line


@pytest.fixture
def model(state):
    fake = FakeModel()
    state["llm"] = fake
    exam = dict(CARD, chunk_id="exam1", doc_id="exam", doc_title="研究生学籍与考试规定",
                section_path="缓考", text="因病申请缓考须附医院诊断证明。")
    state["service"].search = lambda query, **kw: [exam, CARD]
    return fake


QUESTION = "我想要补办校园卡，并且需要申请缓考以及咨询报销方面的问题。"


def smart(query=QUESTION, **extra):
    return client.post("/api/ask", json={"profile": "smart", "query": query, **extra})


def test_multi_task_and_stream(model):
    body = smart().json()
    assert body["model_calls"] == len(model.calls) == 2
    assert body["planner_source"] == "llm"
    assert [part["status"] for part in body["sections"]] == ["answered", "answered", "clarify"]
    assert [c["doc_id"] for c in body["citations"]] == ["card", "exam"]
    assert body["steps"] == body["checklist"] == []
    assert body["result_status"] == "partial"
    assert body["timings_ms"]["total_ms"] >= body["timings_ms"]["first_verified_ms"] >= 0
    lines = list(smart(stream=True, progress=True).iter_lines())
    assert "event: progress" in lines
    assert "<t1>" not in "".join(lines)
    final = json.loads([line[6:] for line in lines if line.startswith("data: ")][-1])
    assert final["sections"] == body["sections"]
    assert final["citations"] == body["citations"]


def test_strict_failure_and_legacy_ablation(state):
    result = smart().json()
    assert result["result_status"] == "unavailable"
    assert result["generation_source"] == "none"
    assert not result["steps"] and not result["citations"]
    assert smart(ablation="no_cite").status_code == 422


def test_wrong_item_and_partial_stream(model):
    model.lines = ["<t1>因病申请缓考须附医院诊断证明[2]。\n", RuntimeError("中断")]
    result = smart().json()
    assert not result["citations"]
    assert "医院" not in result["answer"]
    assert result["result_status"] == "interrupted"


def test_simple_and_clarification(model):
    model.lines = model.lines[:2]
    assert smart("补办校园卡").json()["model_calls"] == 2
    assert smart("我想报销").json()["result_status"] == "clarify"
    assert smart("补办校园卡多少钱").json()["result_status"] == "refused"
    assert len(model.calls) == 4


def test_context_switch_and_ambiguity(model):
    context = {"active_topic": "缓考申请", "active_matter_id": "exam_deferment",
               "recent_turns": [{"query": "我想申请缓考", "topic": "缓考申请"}]}
    model.plan = [model.plan[1]]
    model.lines = ["<t1>因病申请缓考须附医院诊断证明[1]。"]
    assert smart("生病要什么证明", context=context).json()["result_status"] == "answered"
    assert json.loads(model.calls[0][1]["content"])["context"]["active_topic"] == "缓考申请"
    assert smart("补办校园卡", context=context).json()["planner_source"] == "llm"
    context["active_topic"] = "补办校园卡、缓考申请"
    result = smart("那个要多久", context=context).json()
    assert result["result_status"] == "clarify" and len(result["followups"]) == 2


def test_planner_failure_limits_and_no_auto_fallback(model, monkeypatch):
    model.lines = [RuntimeError("不可用")]
    assert smart("补办校园卡").json()["result_status"] == "unavailable"
    monkeypatch.setenv("SMART_MAX_TASKS", "2")
    assert "分批" in smart().json()["answer"]
    model.plan = []
    result = smart("补办校园卡和申请缓考怎么办？").json()
    assert result["result_status"] == "clarify"
    assert result["model_calls"] == 1


def test_actual_corpus_offline(model, state, tmp_path):
    """真实示例文档切块和 BM25 召回，模型仅在测试内按证据编号返回事实。"""
    from datetime import date

    import config
    from agent.knowledge.ingestion import DraftMetadata
    from agent.knowledge.service import KnowledgeService
    from kb.database import KnowledgeDatabase
    from kb.versions import version

    service = KnowledgeService(KnowledgeDatabase(tmp_path / "corpus.sqlite3"),
                               tmp_path / "sources", tmp_path / "index")
    service.database.initialize()
    try:
        for path in sorted((config.ROOT.parent / "app/data/raw").glob("*.txt")):
            with path.open("rb") as stream:
                draft = service.submit(path.name, stream, DraftMetadata("示例", date(2020, 1, 1), path.stem))
            assert service.worker.run_one(task_id=draft.task_id)
            with service.database.connection() as db:
                revision = version(db, draft.version_id)
            job = service.submit_job("publish", draft.version_id, {
                "processing_id": revision["processing_id"], "revision": revision["metadata_revision"],
                "confirm_metadata": True,  # 此处明确采用测试指定的示例日期。
            })
            assert service.worker.run_one(task_id=job)
            assert service.queue.get(job)["status"] == "completed"
        state["chunks"] = service.current_chunks()
        state["service"] = service
        direct = client.post("/api/search", json={"query": QUESTION}).json()
        assert direct["chunks"] and direct["chunks"][0]["score"] > 0
        _assert_sample_answers(model, state)
    finally:
        service.close()


def _assert_sample_answers(model, state):
    assert not model.calls
    result = smart().json()
    assert [part["status"] for part in result["sections"]] == ["answered", "answered", "clarify"]
    tasks = json.loads(model.calls[-1][1]["content"])["tasks"]
    assert not set(tasks[0]["allowed"]).intersection(tasks[1]["allowed"])
    task = local_task("出差报销截止期限是多久？", sop_engine())
    assert len(task.search_queries) == 2
    assert any("三十日内" in hit["text"] for hit in retrieve_task(task, state["service"]).hits)
    with pytest.raises(ValueError, match="无关事项"):
        build_plan(model, "医疗报销需要什么材料？", sop_engine(), {})
    model.plan = [{"topic": "报销", "search_queries": ["报销须提交"], "matter_id": "travel_reimbursement"}]
    assert smart("医疗报销需要什么材料？").json()["result_status"] == "refused"


def test_correct_ambiguous_and_explicit_reimbursement(model):
    model.plan.pop(1)
    engine = sop_engine()
    task = build_plan(model, "补卡要多久？报销窗口在哪？", engine, {}).tasks[1]
    assert not task.need_clarification and "报销窗口" in task.search_queries
    model.plan[1]["need_clarification"] = False
    task = build_plan(model, "补卡要多久？另外咨询报销。", engine, {}).tasks[1]
    assert task.need_clarification and not task.matter_id


def test_model_closing_tag_is_not_a_claim(model):
    model.lines = ["<t1>补办校园卡须本人携带身份证原件到卡务中心办理[1]。</t1>"]
    result = smart("补办校园卡").json()
    assert result["result_status"] == "answered"
    assert not result["problems"] and "</t1>" not in result["answer"]


@pytest.mark.parametrize("stream_mode", ["section", "sentence"])
def test_refusal_cannot_publish_uncited_facts_or_replace_verified_text(model, stream_mode):
    model.lines = [
        "<t1>暂未查到相关规定，补办收费999元。"
        "补办校园卡须本人携带身份证原件到卡务中心办理[1]。"
        "资料未明确收费，但可在其他校区代办。"
    ]
    lines = list(smart("补办校园卡", stream=True, stream_mode=stream_mode).iter_lines())
    payloads = [json.loads(line[6:]) for line in lines if line.startswith("data: ")]
    assert all("999元" not in item.get("text", "") for item in payloads if isinstance(item, dict))
    result = payloads[-1]
    assert result["sections"][0]["status"] == "partial"
    assert "身份证原件" in result["answer"]
    assert "999元" not in result["answer"] and "代办" not in result["answer"]
    assert result["answer"].count("其余信息暂未查到依据") == 1


def test_sentence_stream_publishes_each_verified_sentence(model):
    model.lines = ["<t1>补办校园卡须携带身份证原件[1]。办理地点为卡务中心[1]。"]
    lines = list(smart(stream=True, stream_mode="sentence").iter_lines())
    deltas = [json.loads(line[6:]) for line in lines if line.startswith("data: ")]
    assert [item["text"] for item in deltas if "text" in item] == [
        "补办校园卡须携带身份证原件[1]。", "办理地点为卡务中心[1]。",
    ]


def test_sse_heartbeat_during_slow_model_stream(model, monkeypatch):
    model.delay = 0.7
    monkeypatch.setenv("SSE_HEARTBEAT_INTERVAL", "0.5")
    lines = list(smart("补办校园卡", stream=True, progress=True).iter_lines())
    assert "event: heartbeat" in lines
    assert "event: final" in lines


def test_connect_failure_only_retries_before_output(monkeypatch):
    import httpx
    from agent.llm_guard import guarded_request

    monkeypatch.setenv("LLM_RETRY_BACKOFF", "0.01")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    calls = []

    def attempt(deadline):
        calls.append(deadline)
        if len(calls) == 1:
            raise httpx.ConnectError("建立连接失败")
        yield "开始"
        raise httpx.ConnectError("中断")

    stream = guarded_request(attempt, stream=True, timeout=2)
    assert next(stream) == "开始"
    with pytest.raises(httpx.ConnectError):
        next(stream)
    assert len(calls) == 2 and calls[0] == calls[1]


def test_section_postfix_citations_do_not_move_to_next_sentence():
    from retrieval.cite import verify_section

    accepted, issues = verify_section("出差前须经导师审核同意。[1]出差超过七日须额外审批。[2]", {
        1: "出差前须经导师审核同意。", 2: "出差超过七日须额外审批。",
    })
    assert not issues and len(accepted) == 2
    assert "[1]" in accepted[0] and "[2]" in accepted[1]


def test_review_stops_on_repeat(model, state):
    calls = []

    def plan(messages, temperature):
        calls.append(messages)
        if len(calls) == 1:
            return '{"tasks":[{"topic":"校园卡","intent":"comparison","search_queries":["校内证件"]}]}'
        return '{"adjustments":[{"task":1,"queries":["校园卡新规"]}]}'

    model.chat = plan
    model.lines = model.lines[:2]
    state["service"].search = lambda q, **kw: [CARD] if q == "校园卡新规" else []
    result = smart("校园卡补办").json()
    assert result["retrieval_rounds"] == 2
    assert result["model_calls"] == 4
    assert len(calls) == 3 and result["citations"][0]["chunk_id"] == "card1"


def test_pending_field_and_two_question_limit(model):
    model.plan = [{"topic": "校园卡补办", "intent": "overview", "search_queries": ["校园卡补办"],
                   "pending_field": "挂失情况", "options": ["已挂失", "未挂失"]}]
    model.lines = model.lines[:2]
    first = smart("我想申请补办校园卡").json()
    assert first["sections"][0]["clarification_count"] == 1 and "已挂失" in first["followups"]
    context = {"active_topic": "校园卡补办", "pending_field": "挂失情况", "clarification_count": 2}
    assert not smart("直接查看完整规定", context=context).json()["followups"]
    assert not smart("还不知道", context=context).json()["sections"][0]["clarification"]


def test_stream_listing(model, state):
    from test_reading import documents
    from retrieval.expansion import Reader

    rows = documents()
    state["service"].reader = Reader(rows)
    state["service"].search = lambda *a, **kw: [dict(rows[1], score=1.0)]
    model.plan = [{"topic": "站点开放时间", "intent": "enumeration", "search_queries": ["站点开放时间"],
                   "requested_fields": ["time"]}]
    lines = list(smart("有哪些站点及开放时间", stream=True, structured=True, stream_mode="sentence").iter_lines())
    assert lines.count("event: table_row") == 3
    body = json.loads([line[6:] for line in lines if line.startswith("data: ")][-1])
    assert len(body["citations"]) == 4
    assert "甲站" in body["answer"] and "校车" not in body["answer"]
    assert body["sections"][0]["items"][1]["hours"].endswith("8:00-9:00")


def test_model_never_receives_attachment_path(model, state):
    state["service"].search = lambda *args, **kwargs: [
        dict(CARD, text="path: data/attachments/private.docx\n" + CARD["text"])]
    model.lines = model.lines[:2]
    assert smart("补办校园卡").json()["citations"]
    assert "private.docx" not in str(model.calls)


def test_return_to_earlier_topic(guide_catalog):
    from agent.conversation import resolve_context

    context = {"active_topic": "缓考申请", "active_matter_id": "exam_deferment", "clarification_count": 2,
               "recent_turns": [{"topic": "校园卡补办", "query": "已挂失"},
                                {"topic": "缓考申请", "query": "如何缓考"}]}
    restored = resolve_context("刚才的校园卡补办要什么材料", context, sop_engine())
    assert restored["active_topic"] == "校园卡补办"
    assert not restored.get("clarification_count")


def test_overview_uses_evidence_options(model, state):
    from test_relations import RULES

    model.plan = [{"topic": "免修", "intent": "overview", "pending_field": "资格条件",
                   "search_queries": ["免修"]}]
    state["service"].search = lambda *args, **kwargs: [
        dict(CARD, doc_title="免修通知", text="免修适用于研究生。\n" + RULES)]
    model.lines = ["<t1>免修适用于研究生[1]。"]
    result = smart("我想申请免修").json()
    assert "托福" in result["followups"]
    assert "资格条件是什么" not in result["answer"]
