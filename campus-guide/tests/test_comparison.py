"""仅用题库与响应样本验证同题对照评分。"""
import json

import pytest

from eval.run_comparison import MODES, QUESTIONS, history_for, run, score, summarize


def test_case_set_and_selection():
    cases = json.loads(QUESTIONS.read_text("utf-8"))
    assert len(cases) == len({case["id"] for case in cases}) == 60
    assert len({case["category"] for case in cases}) == 8
    assert list(MODES) == ["search", "qa"]
    with pytest.raises(ValueError, match="题号"):
        run("http://localhost", None, 1, ["missing"])


def test_followup_context_becomes_history():
    assert history_for({"question": "x"}) == []
    history = history_for({"question": "x", "context": "考研英语免修"})
    assert [turn["role"] for turn in history] == ["user", "assistant"]
    assert history[0]["content"] == "考研英语免修"


def test_comparison_denominators():
    case = {"id": "test", "category": "澄清", "question": "报账",
            "parts": [{"topic": "报销", "clarify": True}]}
    record = {"mode": "qa", "first_ms": None, "latency_ms": 12}
    clarify = {"result_status": "clarify", "answer": "你要报哪类费用？",
               "clarification": {"question": "你要报哪类费用？", "options": ["差旅", "办公"]},
               "model_calls": 1, "tool_trace": [{"tool": "ask_user"}], "timings_ms": {"first_delta_ms": 900}}
    good = score(case, dict(record, body=clarify))
    error = score(case, dict(record, body={"result_status": "unavailable"}))
    wrong = score(case, dict(record, body={"answer": "未查到相关规定。", "result_status": "refused"}))
    metrics = summarize([good, error, wrong])
    assert metrics["count"] == 3 and metrics["errors"] == metrics["passed"] == 1
    assert metrics["complete"] == 0.5
    assert metrics["part_completion"] == {"passed": 1, "total": 2, "rate": 0.5}
    assert metrics["refusal_accuracy"]["rate"] is None
    assert metrics["tools"] == 1 and metrics["refused"] == 1
    assert good["first_delta_ms"] == 900 and good["tool_calls"] == 1
    search = score(case, dict(record, mode="search", body={"chunks": []}))
    assert search["complete"] is None and search["model_calls"] == 0
