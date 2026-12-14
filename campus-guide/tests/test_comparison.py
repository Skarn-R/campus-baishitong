"""仅用题库与响应样本验证同题对照评分。"""
import json

import pytest

from eval.run_comparison import QUESTIONS, run, score, summarize


def test_case_set_and_selection():
    cases = json.loads(QUESTIONS.read_text("utf-8"))
    assert len(cases) == len({case["id"] for case in cases}) == 60
    assert len({case["category"] for case in cases}) == 8
    with pytest.raises(ValueError, match="题号"):
        run("http://localhost", None, 1, ["missing"])


def test_comparison_denominators():
    case = {"id": "test", "category": "澄清", "question": "报账",
            "parts": [{"topic": "报销", "clarify": True}]}
    record = {"mode": "smart", "first_ms": None, "latency_ms": 12}
    body = {"sections": [{"topic": "报销咨询", "status": "clarify"}]}
    good = score(case, dict(record, body=body))
    error = score(case, dict(record, body={"result_status": "unavailable"}))
    wrong = score(case, dict(record, body={"answer": "未查到相关规定。"}))
    metrics = summarize([good, error, wrong])
    assert metrics["count"] == 3 and metrics["errors"] == metrics["passed"] == 1
    assert metrics["complete"] == 0.5
    assert metrics["part_completion"] == {"passed": 1, "total": 2, "rate": 0.5}
    assert metrics["refusal_accuracy"]["rate"] is None
    search = score(case, dict(record, mode="search", body={"chunks": []}))
    assert search["complete"] is None and search["model_calls"] == 0
