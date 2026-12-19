# -*- coding: utf-8 -*-
"""配置、评测汇总接口与评测脚本纯函数测试。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from agent.api import app

client = TestClient(app)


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
            "mode": "qa", "label": "智能问答", "questions": 30, "answered": 26,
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
    assert body["compare_rag"][0]["label"] == "智能问答"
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



def test_qa_config_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("QA_TOTAL_TIMEOUT", "QA_MAX_MODEL_CALLS", "QA_MAX_EVIDENCE", "QA_FORCE_ANSWER_SECONDS",
                 "CHAT_CONTEXT_TURNS", "CHAT_CONTEXT_MAX_CHARS"):
        monkeypatch.delenv(name, raising=False)
    assert config.qa_total_timeout() == 60
    assert config.qa_max_model_calls() == 4
    assert config.qa_max_evidence() == 40
    assert config.qa_force_answer_seconds() == 20
    assert config.context_turns() == 4
    assert config.context_chars() == 3000


def test_refusal_detection_uses_status_or_marker() -> None:
    from eval.run_eval import _is_refused

    assert _is_refused({"result_status": "refused", "answer": "", "citations": []})
    assert _is_refused({"result_status": "answered", "answer": "这个我暂时没查到相关规定。"})
    assert not _is_refused({"result_status": "answered", "answer": "游泳馆一般在下午开放。"})


def test_answer_coverage_counts_standard_tokens() -> None:
    from eval.run_eval import answer_coverage

    assert answer_coverage("出差结束后三十日内提交报销申请", "出差结束后三十日内提交报销申请。") == 1.0
    assert answer_coverage("出差结束后三十日内提交报销申请", "出差前需要审批") < 0.6


def test_answer_point_coverage_requires_every_annotated_point() -> None:
    from eval.run_eval import answer_point_coverage

    assert answer_point_coverage("出差结束后三十日内报销|缓考应在三日内补交材料", "出差结束后三十日内报销") == (1, 2, 0.5)
    assert answer_point_coverage("出差结束后三十日内报销|缓考应在三日内补交材料", "出差结束后三十日内报销，缓考应在三日内补交材料") == (2, 2, 1.0)


class _Response:
    def __init__(self, status_code: int = 200, body: dict | None = None, headers: dict | None = None) -> None:
        self.status_code = status_code
        self._body = body or {}
        self.headers = headers or {}

    def json(self) -> dict:
        return self._body


class _Client:
    """按顺序返回预设响应，并记录请求地址与负载。"""

    def __init__(self, *responses: _Response) -> None:
        self.responses = list(responses)
        self.requests: list[tuple[str, dict]] = []

    def post(self, url: str, json: dict) -> _Response:
        self.requests.append((url, json))
        return self.responses.pop(0)


def test_eval_unavailable_is_retried_and_flagged() -> None:
    from eval.run_eval import _ask

    client = _Client(
        _Response(body={"answer": "", "result_status": "unavailable"}),
        _Response(body={"answer": "出差坐飞机选经济舱 [1]。", "result_status": "answered"}),
    )
    body = _ask(client, "http://x", "问题", "qa", retries=2, retry_wait=0)
    assert len(client.requests) == 2
    assert client.requests[0][0] == "http://x/api/ask"
    assert client.requests[0][1] == {"query": "问题", "stream": False}
    assert body["result_status"] == "answered"
    assert not body.get("degraded")
    assert body["retries_attempted"] == 1

    exhausted = _ask(_Client(_Response(body={"result_status": "unavailable"})), "http://x", "问题", "qa", retries=0)
    assert exhausted["degraded"] is True


def test_eval_retries_rate_limit_without_marking_degraded() -> None:
    from eval.run_eval import _ask

    client = _Client(_Response(429, headers={"Retry-After": "0"}), _Response(body={"answer": "答案 [1]"}))
    body = _ask(client, "http://x", "问题", "qa", retries=2, retry_wait=0)
    assert len(client.requests) == 2
    assert body["retries_attempted"] == 1
    assert not body.get("error") and not body.get("degraded")


def test_failed_request_is_not_counted_as_degraded() -> None:
    from eval.run_eval import _ask

    body = _ask(_Client(_Response(429, headers={"Retry-After": "0"})), "http://x", "问题", "qa", retries=0, retry_wait=0)
    assert body["error"] == "HTTP 429"
    assert not body.get("degraded")
    assert body["retries_attempted"] == 0


def test_search_mode_uses_search_endpoint_and_positive_chunks() -> None:
    from eval.run_eval import _ask

    client = _Client(_Response(body={"chunks": [
        {"doc_id": "d1", "text": "三十日内报销", "score": 0.4},
        {"doc_id": "d2", "text": "无关", "score": 0},
    ]}))
    body = _ask(client, "http://x", "报销", "search", retries=0)
    assert client.requests[0][0] == "http://x/api/search"
    assert "stream" not in client.requests[0][1]
    assert [c["doc_id"] for c in body["citations"]] == ["d1"]
    assert body["answer"] == "三十日内报销"
    assert body["model_calls"] == 0 and body["tool_trace"] == []

    empty = _ask(_Client(_Response(body={"chunks": []})), "http://x", "报销", "search", retries=0)
    assert empty["result_status"] == "refused"


def _row(**extra) -> dict:
    row = {
        "mode": "qa", "source_doc_id": "d1", "citations": [{"doc_id": "d1"}],
        "is_refuse": False, "refused": False, "points_covered": 1, "points_required": 1,
        "problems": [], "latency_ms": 200, "degraded": False,
        "model_calls": 2, "tool_calls": 3, "first_delta_ms": 800,
    }
    return {**row, **extra}


def test_eval_metrics_exclude_errors_and_count_calls() -> None:
    from eval.run_eval import _mode_metrics

    metrics = _mode_metrics([
        _row(),
        _row(model_calls=4, tool_calls=1, latency_ms=400, first_delta_ms=1200, problems=[{"sentence": "x"}]),
        _row(error="HTTP 429", latency_ms=2, degraded=True),
    ])
    assert metrics["answer_correct_rate"] == 1.0
    assert metrics["citation_pass_rate"] == 0.5
    assert metrics["request_errors"] == 1
    assert metrics["degraded_answers"] == 0
    assert metrics["avg_latency_ms"] == 300
    assert metrics["avg_model_calls"] == 3.0
    assert metrics["avg_tool_calls"] == 2.0
    assert metrics["avg_first_delta_ms"] == 1000
    assert metrics["p95_first_delta_ms"] == 1200


def test_eval_metrics_search_skips_refusal_and_citation_checks() -> None:
    from eval.run_eval import _mode_metrics

    metrics = _mode_metrics([_row(mode="search", is_refuse=True, refused=True), _row(mode="search")])
    assert metrics["citation_pass_rate"] is None
    assert metrics["refuse_questions"] == 0
    assert metrics["answer_questions"] == 1


def test_eval_table_has_no_ablation_columns_and_shows_calls() -> None:
    from eval.run_eval import MODES, _mode_metrics, _table

    assert MODES == ("search", "qa")
    items = [
        {"mode": "search", "label": "资料检索", **_mode_metrics([_row(mode="search")])},
        {"mode": "qa", "label": "智能问答", **_mode_metrics([_row()])},
    ]
    table = _table(items)
    assert "平均模型调用" in table and "平均工具调用" in table and "平均首句耗时" in table
    assert "降级" not in table
    assert "| 智能问答 | 1 |" in table and "3.00" in table


def test_eval_rejects_unknown_mode(tmp_path: Path) -> None:
    from eval.run_eval import run_eval

    with pytest.raises(ValueError, match="评测模式"):
        run_eval("http://x", tmp_path / "q.csv", mode="no_cite")
