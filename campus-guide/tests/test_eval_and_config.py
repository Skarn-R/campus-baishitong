# -*- coding: utf-8 -*-
"""配置、消融问答与评测汇总测试。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import agent.api as api_module
import config
from agent.api import app

client = TestClient(app)


@pytest.fixture()
def fake_state(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """用固定检索结果替换真实状态，避免测试依赖网络与大模型。"""
    calls: dict[str, Any] = {"search_modes": [], "verify_called": 0}

    class FakeRouter:
        def route(self, query: str) -> dict[str, str]:
            return {"route": "qa"}

    class FakeService:
        def search(self, query: str, top_k: int, mode: str | None = None) -> list[dict[str, Any]]:
            calls["search_modes"].append(mode)
            return [{
                "chunk_id": "d1_p0_c000", "doc_id": "d1",
                "text": "出差结束后三十日内提交报销申请。",
                "doc_title": "差旅费报销管理办法", "section_path": "第四章",
                "page": None, "score": 0.5, "source_url": None,
            }]

        def verify(self, answer: str, citations: dict[int, str]) -> list[dict[str, str]]:
            calls["verify_called"] += 1
            return [{"sentence": "没有出处的句子", "reason": "没有标注出处"}]

    class FakeStreamed:
        def __init__(self, answer: str) -> None:
            self.result = {"answer": answer, "used": [1], "confidence": "medium"}
            self.from_llm = True

        def __iter__(self):
            yield self.result["answer"]

    class FakeGenerator:
        def stream(
            self,
            query: str,
            chunks: list[Any],
            allow_empty: bool = False,
            subqueries: list[str] | None = None,
            missing_subqueries: list[str] | None = None,
            require_citations: bool = True,
            subquery_sources: list[dict[str, object]] | None = None,
        ) -> FakeStreamed:
            calls["allow_empty"] = allow_empty
            calls["subqueries"] = subqueries
            calls["missing_subqueries"] = missing_subqueries
            calls["require_citations"] = require_citations
            calls["subquery_sources"] = subquery_sources
            if allow_empty:
                return FakeStreamed("一般高校游泳馆在下午开放，具体时间请咨询场馆。")
            return FakeStreamed("出差结束后三十日内提交报销申请 [1]。")

    monkeypatch.setattr(api_module, "get_state", lambda: {
        "router": FakeRouter(), "service": FakeService(), "generator": FakeGenerator(), "llm": None,
    })
    return calls


def test_default_ask_uses_hybrid_and_verifies(fake_state: dict[str, Any]) -> None:
    response = client.post("/api/ask", json={"query": "报销要多久内提交"})
    assert response.status_code == 200
    body = response.json()
    assert body["ablation"] is None
    assert body["generation_source"] == "llm"
    assert fake_state["search_modes"] == [None]
    assert fake_state["verify_called"] == 1
    assert body["citations"][0]["doc_id"] == "d1"
    assert body["problems"] and body["problems"][0]["reason"] == "没有标注出处"
    assert body["confidence"]["level"] == "medium"


def test_coordinated_question_splits_only_clear_two_subject_questions() -> None:
    assert api_module._split_coordinated_query("出差报销和缓考补交材料分别要在什么时限内完成？") == [
        "出差报销要在什么时限内完成？",
        "缓考补交材料要在什么时限内完成？",
    ]
    assert api_module._split_coordinated_query("哪些事项需要导师审核？") == ["哪些事项需要导师审核？"]
    assert api_module._split_coordinated_query("校园卡挂失和差旅报销分别在哪里办理？") == [
        "校园卡挂失分别在哪里办理？",
        "差旅报销分别在哪里办理？",
    ]
    assert api_module._split_coordinated_query("出差和请假超过一定天数时需要更高层级审批，分别是谁审批？") == [
        "出差超过多少天需要谁审批？",
        "请假超过多少天需要谁审批？",
    ]


def test_no_retrieval_skips_search_and_generates_directly(fake_state: dict[str, Any]) -> None:
    response = client.post("/api/ask", json={"query": "学校游泳馆几点开门", "ablation": "no_retrieval"})
    assert response.status_code == 200
    body = response.json()
    assert fake_state["search_modes"] == []
    assert fake_state["allow_empty"] is True
    assert body["ablation"] == "no_retrieval"
    assert body["citations"] == []
    assert body["confidence"]["level"] == "low"


@pytest.mark.parametrize(
    "ablation,mode",
    [("vector_only", "vector_only"), ("bm25_only", "bm25_only"),
     ("no_rrf", "no_rrf"), ("no_rerank", "no_rerank"), ("no_cite", None)],
)
def test_ablation_passes_retrieval_mode(fake_state: dict[str, Any], ablation: str, mode: str | None) -> None:
    response = client.post("/api/ask", json={"query": "报销材料", "ablation": ablation})
    assert response.status_code == 200
    assert fake_state["search_modes"] == [mode]


def test_no_cite_omits_citation_requirement_and_validation(fake_state: dict[str, Any]) -> None:
    response = client.post("/api/ask", json={"query": "报销材料", "ablation": "no_cite"})
    body = response.json()
    assert fake_state["require_citations"] is False
    assert fake_state["verify_called"] == 0
    assert body["generation_source"] == "llm"
    assert body["problems"] == []
    assert body["confidence"]["level"] == "medium"


def test_coordinated_retrieval_keeps_supported_subquery_when_other_is_weak(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    strong_hit = {
        "chunk_id": "d1_p0_c000", "doc_id": "d1", "text": "差旅报销在出差结束后三十日内完成。",
        "doc_title": "差旅办法", "section_path": "期限", "page": None, "score": 0.4, "source_url": None,
    }

    class FakeService:
        def search(self, query: str, top_k: int, mode: str | None = None) -> list[dict[str, Any]]:
            calls.append(query)
            if "出差报销" in query:
                return [dict(strong_hit)]
            return [{**strong_hit, "chunk_id": "d2_p0_c000", "score": 0.01, "doc_id": "d2"}]

        def verify(self, answer: str, citations: dict[int, str]) -> list[dict[str, str]]:
            return []

    state = {
        "router": type("Router", (), {"route": lambda self, query: {"route": "qa"}})(),
        "service": FakeService(),
        "generator": type("Generator", (), {"stream": lambda *args, **kwargs: None})(),
        "llm": None,
    }
    monkeypatch.setattr(api_module, "get_state", lambda: state)
    route, hits, early, extras = api_module._plan_ask(
        "出差报销和缓考补交材料分别要在什么时限内完成？"
    )
    assert route == "qa"
    assert calls == ["出差报销要在什么时限内完成？", "缓考补交材料要在什么时限内完成？"]
    assert [hit["doc_id"] for hit in hits] == ["d1"]
    assert early is None
    assert extras["missing_subqueries"] == ["缓考补交材料要在什么时限内完成？"]
    assert extras["subquery_sources"] == [
        {"query": "出差报销要在什么时限内完成？", "chunk_ids": ["d1_p0_c000"]},
        {"query": "缓考补交材料要在什么时限内完成？", "chunk_ids": []},
    ]


def test_low_retrieval_clarification_uses_refusal_marker(fake_state: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """弱相关命中时先声明依据不足，再给澄清方向。"""
    original_get_state = api_module.get_state
    state = original_get_state()
    original_search = state["service"].search

    class WeakService:
        def search(self, query: str, top_k: int, mode: str | None = None) -> list[dict[str, Any]]:
            hits = original_search(query, top_k, mode)
            for hit in hits:
                hit["score"] = 0.01
            return hits

        def verify(self, answer: str, citations: dict[int, str]) -> list[dict[str, str]]:
            return []

    state["service"] = WeakService()
    monkeypatch.setattr(api_module, "get_state", lambda: state)
    response = client.post("/api/ask", json={"query": "報销材料具体在哪里"})
    assert response.status_code == 200
    body = response.json()
    assert "没查到相关规定" in body["answer"]
    assert body["confidence"]["level"] == "low"
    assert body["followups"]


def test_answer_prompt_prioritizes_question_and_citation_support(tmp_path: Path) -> None:
    from agent.generate import AnswerGenerator

    generator = AnswerGenerator(None, tmp_path / "missing-prompt.txt")
    assert "只回答被问到的要点" in generator.system_prompt
    assert "只能依据【材料】" in generator.system_prompt
    assert "没查到相关规定" in generator.system_prompt


def test_multi_question_generation_context_requests_subanswer_coverage(tmp_path: Path) -> None:
    from agent.generate import AnswerGenerator

    generator = AnswerGenerator(None, tmp_path / "missing-prompt.txt")
    messages = generator._messages(
        "出差报销和缓考分别何时完成？",
        [],
        subqueries=["出差报销何时完成？", "缓考何时完成？"],
        missing_subqueries=["缓考何时完成？"],
    )
    prompt = messages[1]["content"]
    assert "已分别检索" in prompt
    assert "缓考何时完成" in prompt
    assert "不得猜测" in prompt


def test_invalid_ablation_is_rejected() -> None:
    assert client.post("/api/ask", json={"query": "报销", "ablation": "unknown"}).status_code == 422


def test_config_reads_env_at_call_time(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOP_K", "9")
    monkeypatch.setenv("RECALL_N", "33")
    monkeypatch.setenv("RRF_K", "77")
    assert config.top_k() == 9
    assert config.recall_n() == 33
    assert config.rrf_k() == 77
    monkeypatch.setenv("TOP_K", "invalid")
    assert config.top_k() == 5


def test_eval_summary_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "eval_results_dir", lambda: tmp_path / "no-runs")
    monkeypatch.setattr(config, "eval_summary_path", lambda: tmp_path / "missing.json")
    body = client.get("/api/eval/summary").json()
    assert body["available"] is False
    assert body["compare_rag"] == []
    assert body["available_runs"] == []


def test_eval_summary_reads_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """旧版扁平结果仍可读取，作为没有时间目录时的回退。"""
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "generated_at": "2026-12-08T01:00:00",
        "total_questions": 30,
        "run_meta": {"docs": 3, "chunks": 16, "model": "deepseek-chat"},
        "compare_rag": [{
            "mode": "", "label": "完整系统", "questions": 30, "answered": 26,
            "cite_hit_rate": 0.8, "answer_correct_rate": 0.7,
            "refuse_correct_rate": 0.9, "citation_pass_rate": None,
            "avg_latency_ms": 4200, "p50_latency_ms": 3900, "p95_latency_ms": 6500,
            "request_errors": 1, "degraded_answers": 2,
        }],
        "compare_recall": [],
        "ablation": [],
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(config, "eval_results_dir", lambda: tmp_path / "no-runs")
    monkeypatch.setattr(config, "eval_summary_path", lambda: path)
    body = client.get("/api/eval/summary").json()
    assert body["available"] is True
    assert body["run_id"] is None
    assert body["total_questions"] == 30
    assert body["compare_rag"][0]["label"] == "完整系统"
    assert body["compare_rag"][0]["citation_pass_rate"] is None
    assert body["compare_rag"][0]["p95_latency_ms"] == 6500
    assert body["run_meta"]["model"] == "deepseek-chat"


def _write_run(base: Path, run_id: str, total: int) -> None:
    """在结果根目录下写一个最小可读的批次。"""
    folder = base / run_id
    folder.mkdir(parents=True)
    (folder / "summary.json").write_text(json.dumps({
        "generated_at": "2026-12-13T01:47:31",
        "total_questions": total,
        "run_meta": {"model": "deepseek-v4.1-flash"},
        "compare_rag": [],
        "compare_recall": [],
        "ablation": [],
    }, ensure_ascii=False), encoding="utf-8")


def test_eval_summary_switches_between_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """默认取最新批次，显式 run 可切换，未知批次返回 404。"""
    _write_run(tmp_path, "20261211_222903", 30)
    _write_run(tmp_path, "20261213_012219", 42)
    monkeypatch.setattr(config, "eval_results_dir", lambda: tmp_path)

    latest = client.get("/api/eval/summary").json()
    assert latest["run_id"] == "20261213_012219"
    assert latest["available_runs"] == ["20261213_012219", "20261211_222903"]
    assert latest["total_questions"] == 42

    older = client.get("/api/eval/summary", params={"run": "20261211_222903"}).json()
    assert older["run_id"] == "20261211_222903"
    assert older["total_questions"] == 30

    assert client.get("/api/eval/summary", params={"run": "20260101_000000"}).status_code == 404


def test_eval_summary_ignores_non_run_directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """目录名不符合时间格式或缺少 summary.json 时不计入批次列表。"""
    _write_run(tmp_path, "20261213_012219", 30)
    (tmp_path / "full_20261213_012219").mkdir()
    (tmp_path / "notes").mkdir()
    monkeypatch.setattr(config, "eval_results_dir", lambda: tmp_path)
    body = client.get("/api/eval/summary").json()
    assert body["available_runs"] == ["20261213_012219"]


def test_refusal_detection_uses_answer_marker() -> None:
    """无检索直答没有引用，不能据此判为拒答。"""
    from eval.run_eval import _is_refused

    assert _is_refused({"answer": "这个我暂时没查到相关规定。建议咨询相关部门。", "citations": []})
    assert not _is_refused({"answer": "游泳馆一般在下午开放。", "confidence": {"level": "low"}, "citations": []})


def test_answer_coverage_counts_standard_tokens() -> None:
    from eval.run_eval import answer_coverage

    assert answer_coverage("出差结束后三十日内提交报销申请", "出差结束后三十日内提交报销申请。") == 1.0
    assert answer_coverage("出差结束后三十日内提交报销申请", "出差前需要审批") < 0.6


def test_hybrid_search_modes_order_candidates() -> None:
    """单路模式按各自分数排序；默认模式按重排分数排序。"""
    from retrieval.hybrid import HybridRetriever

    class FakeReranker:
        def score(self, query: str, texts: list[str]) -> list[float]:
            return [0.9 if "B" in text else 0.1 for text in texts]

    chunks = [
        {"chunk_id": "a", "doc_id": "d", "text": "A 文档", "doc_title": "A", "section_path": "", "page": None, "source_url": None},
        {"chunk_id": "b", "doc_id": "d", "text": "B 文档", "doc_title": "B", "section_path": "", "page": None, "source_url": None},
    ]
    retriever = HybridRetriever(chunks, embedder=None, collection=None, reranker=FakeReranker(), recall_n=5)  # type: ignore[arg-type]
    retriever._vector_recall = lambda query, filters: [("b", 0.9), ("a", 0.8)]  # type: ignore[method-assign]
    retriever._bm25_recall = lambda query, filters: [("a", 0.9)]  # type: ignore[method-assign]

    assert retriever.search("q", top_k=2, mode="vector_only")[0]["chunk_id"] == "b"
    assert retriever.search("q", top_k=2, mode="bm25_only")[0]["chunk_id"] == "a"
    assert retriever.search("q", top_k=2)[0]["chunk_id"] == "b"
    assert retriever.search("q", top_k=2, mode="no_rerank")[0]["chunk_id"] == "a"
    with pytest.raises(ValueError):
        retriever.search("q", top_k=2, mode="bogus")


def test_degraded_detection() -> None:
    from eval.run_eval import _looks_degraded

    assert _looks_degraded({"answer": "我查到这些内容：\n1. 兜底 [1]"}, None)
    assert not _looks_degraded({"answer": "出差坐飞机选经济舱 [1]。"}, None)
    assert not _looks_degraded({"answer": "这个我暂时没查到相关规定。"}, "no_retrieval")
    assert _looks_degraded({"answer": "依据材料给出回答。", "generation_source": "extractive"}, None)
    assert not _looks_degraded({"answer": "我查到这些内容：", "generation_source": "llm"}, None)


def test_eval_retries_degraded_answer() -> None:
    from eval.run_eval import _ask

    class FakeResponse:
        def __init__(self, body: dict) -> None:
            self.status_code = 200
            self._body = body

        def json(self) -> dict:
            return self._body

    class FakeClient:
        def __init__(self) -> None:
            self.calls = 0

        def post(self, url: str, json: dict) -> FakeResponse:
            self.calls += 1
            if self.calls == 1:
                return FakeResponse({"answer": "我查到这些内容：\n1. 兜底 [1]", "confidence": {"level": "medium"}})
            return FakeResponse({"answer": "出差坐飞机选经济舱 [1]。", "confidence": {"level": "high"}})

    client = FakeClient()
    body = _ask(client, "http://x", "问题", None, retries=2, retry_wait=0)
    assert client.calls == 2
    assert body["confidence"]["level"] == "high"
    assert not body.get("degraded")
    assert body["retries_attempted"] == 1


def test_eval_retries_rate_limit_without_marking_degraded() -> None:
    from eval.run_eval import _ask

    class FakeResponse:
        def __init__(self, status_code: int, body: dict | None = None, headers: dict | None = None) -> None:
            self.status_code = status_code
            self._body = body or {}
            self.headers = headers or {}

        def json(self) -> dict:
            return self._body

    class FakeClient:
        def __init__(self) -> None:
            self.calls = 0

        def post(self, url: str, json: dict) -> FakeResponse:
            self.calls += 1
            if self.calls == 1:
                return FakeResponse(429, headers={"Retry-After": "0"})
            return FakeResponse(200, {"answer": "答案 [1]"})

    client = FakeClient()
    body = _ask(client, "http://x", "问题", None, retries=2, retry_wait=0)
    assert client.calls == 2
    assert body["retries_attempted"] == 1
    assert not body.get("error")
    assert not body.get("degraded")


def test_failed_request_is_not_counted_as_degraded() -> None:
    from eval.run_eval import _ask

    class FakeResponse:
        status_code = 429
        headers = {"Retry-After": "0"}

    class FakeClient:
        def post(self, url: str, json: dict) -> FakeResponse:
            return FakeResponse()

    body = _ask(FakeClient(), "http://x", "问题", None, retries=0, retry_wait=0)
    assert body["error"] == "HTTP 429"
    assert not body.get("degraded")
    assert body["retries_attempted"] == 0


def test_answer_point_coverage_requires_every_annotated_point() -> None:
    from eval.run_eval import answer_point_coverage

    assert answer_point_coverage("出差结束后三十日内报销|缓考应在三日内补交材料", "出差结束后三十日内报销") == (1, 2, 0.5)
    assert answer_point_coverage("出差结束后三十日内报销|缓考应在三日内补交材料", "出差结束后三十日内报销，缓考应在三日内补交材料") == (2, 2, 1.0)


def test_no_cite_prompt_removes_inline_citation_requirement(tmp_path: Path) -> None:
    from agent.generate import AnswerGenerator

    generator = AnswerGenerator(None, tmp_path / "missing-prompt.txt")
    system = generator._messages("问题", [{"text": "材料", "doc_title": "标题", "page": None, "section_path": ""}], require_citations=False)[0]["content"]
    assert "不输出来源编号或引用标记" in system
    assert "事实句末必须标注" not in system


def test_extractive_no_cite_answer_has_no_inline_references(tmp_path: Path) -> None:
    from agent.generate import AnswerGenerator
    from agent.generate import StreamedAnswer

    generator = AnswerGenerator(None, tmp_path / "missing-prompt.txt")
    streamed = StreamedAnswer(
        generator,
        "报销需要提交什么材料",
        [{"text": "报销需要提交出差审批单和报销单材料。", "chunk_id": "c1", "doc_title": "办法", "section_path": "", "page": None}],
        require_citations=False,
    )
    answer = "".join(streamed)
    assert "[1]" not in answer
    assert streamed.result["used"] == [1]


def test_multi_question_prompt_maps_evidence_to_each_subquery(tmp_path: Path) -> None:
    from agent.generate import AnswerGenerator

    generator = AnswerGenerator(None, tmp_path / "missing-prompt.txt")
    messages = generator._messages(
        "A和B分别是什么？",
        [
            {"chunk_id": "a", "text": "A证据", "doc_title": "A", "page": None, "section_path": ""},
            {"chunk_id": "b", "text": "B证据", "doc_title": "B", "page": None, "section_path": ""},
        ],
        subqueries=["A是什么？", "B是什么？"],
        subquery_sources=[
            {"query": "A是什么？", "chunk_ids": ["a"]},
            {"query": "B是什么？", "chunk_ids": []},
        ],
    )
    prompt = messages[1]["content"]
    assert "A是什么？：[1]" in prompt
    assert "B是什么？：无足够材料" in prompt


def test_eval_metrics_exclude_errors_and_mark_no_cite_validation_na() -> None:
    from eval.run_eval import _mode_metrics

    base = {
        "mode": "no_cite", "source_doc_id": "d1", "citations": [{"doc_id": "d1"}],
        "is_refuse": False, "refused": False, "points_covered": 1, "points_required": 1,
        "problems": [], "latency_ms": 200, "degraded": False,
    }
    metrics = _mode_metrics([
        base,
        {**base, "error": "HTTP 429", "latency_ms": 2, "degraded": True},
    ])
    assert metrics["answer_correct_rate"] == 1.0
    assert metrics["citation_pass_rate"] is None
    assert metrics["request_errors"] == 1
    assert metrics["degraded_answers"] == 0
    assert metrics["avg_latency_ms"] == 200
