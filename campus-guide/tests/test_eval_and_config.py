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
        def stream(self, query: str, chunks: list[Any], allow_empty: bool = False) -> FakeStreamed:
            calls["allow_empty"] = allow_empty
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
    assert fake_state["search_modes"] == [None]
    assert fake_state["verify_called"] == 1
    assert body["citations"][0]["doc_id"] == "d1"
    assert body["problems"] and body["problems"][0]["reason"] == "没有标注出处"
    assert body["confidence"]["level"] == "medium"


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


def test_no_cite_still_reports_problems_but_keeps_high_confidence(fake_state: dict[str, Any]) -> None:
    response = client.post("/api/ask", json={"query": "报销材料", "ablation": "no_cite"})
    body = response.json()
    assert body["problems"]
    assert body["confidence"]["level"] == "high"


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
    monkeypatch.setattr(config, "eval_summary_path", lambda: tmp_path / "missing.json")
    body = client.get("/api/eval/summary").json()
    assert body["available"] is False
    assert body["compare_rag"] == []


def test_eval_summary_reads_results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "summary.json"
    path.write_text(json.dumps({
        "generated_at": "2026-12-08T01:00:00",
        "total_questions": 30,
        "run_meta": {"docs": 3, "chunks": 16, "model": "deepseek-chat"},
        "compare_rag": [{
            "mode": "", "label": "完整系统", "questions": 30, "answered": 26,
            "cite_hit_rate": 0.8, "answer_correct_rate": 0.7,
            "refuse_correct_rate": 0.9, "citation_pass_rate": 0.6,
            "avg_latency_ms": 4200, "p50_latency_ms": 3900,
        }],
        "compare_recall": [],
        "ablation": [],
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(config, "eval_summary_path", lambda: path)
    body = client.get("/api/eval/summary").json()
    assert body["available"] is True
    assert body["total_questions"] == 30
    assert body["compare_rag"][0]["label"] == "完整系统"
    assert body["run_meta"]["model"] == "deepseek-chat"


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

    assert _looks_degraded({"answer": "我查到这些内容：\n1. 出差前审批 [1]"}, None)
    assert not _looks_degraded({"answer": "出差坐飞机选经济舱 [1]。"}, None)
    assert _looks_degraded({"answer": "这个我暂时没查到相关规定。"}, "no_retrieval")
    assert not _looks_degraded({"answer": "这个我暂时没查到相关规定。"}, None)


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
