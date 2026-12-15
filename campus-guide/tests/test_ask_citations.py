"""问答只展示实际引用且有支撑的块；覆盖 JSON 和流式响应。"""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import agent.api as api
from agent.api.routers import ask
from retrieval.cite import verify_citations


@pytest.mark.parametrize(("answer", "expected"), [
    ("报销应在30日内提交[1][2][2][3][99]。缓考材料交教务处[4]。", [2, 4]),
    ("报销应在30日内提交[2][5]。", [2, 5]),
    ("报销应在30日内提交[2]。缓考材料交教务处[2]。", []),
    ("报销应在30日内提交。", []),
    ("报销应在30日内提交[2]。这个我暂时没查到相关规定。", [2]),
    ("这个我暂时没查到相关规定[2]。", []),
    ("[2]。", []),
])
def test_ask_verified_citations(monkeypatch, answer, expected):
    texts = ["报销应在60日内提交", "报销应在30日内提交", "校车时刻表", "缓考材料交教务处", "报销应在30日内提交"]
    hits = [
        dict(chunk_id=f"c{i}", doc_id="甲" if i != 4 else "乙", doc_title="测试材料",
             section_path="", page=i, text=text, source_url=None, score=1.0)
        for i, text in enumerate(texts, 1)
    ]

    class Stream:
        from_llm = True
        result = {"answer": answer, "used": [1], "confidence": "medium"}

        def __iter__(self):
            yield answer[:2]
            yield answer[2:]

    monkeypatch.setattr(ask, "_ASK_BUCKETS", {})
    monkeypatch.setattr(api, "get_state", lambda: {
        "router": SimpleNamespace(route=lambda q: {"route": "qa"}),
        "service": SimpleNamespace(search=lambda *a, **kw: hits, verify=verify_citations),
        "generator": SimpleNamespace(stream=lambda *a, **kw: Stream()),
    })
    client = TestClient(api.app)
    body = client.post("/api/ask", json={"query": "报销"}).json()
    assert [c["idx"] for c in body["citations"]] == expected
    assert [c["chunk_id"] for c in body["citations"]] == [f"c{i}" for i in expected]
    assert all(set(p) == {"sentence", "reason"} for p in body["problems"])
    response = client.post("/api/ask", json={"query": "报销", "stream": True})
    names, data = [], []
    for line in response.iter_lines():
        if line.startswith("event: "):
            names.append(line[7:])
        elif line.startswith("data: "):
            data.append(json.loads(line[6:]))
    assert names == ["meta", "delta", "delta"] + (["citations"] if expected else []) + ["final"]
    assert data[-1]["citations"] == body["citations"]
    if expected:
        assert data[-2] == body["citations"]


def test_balanced_hits_share_evidence_without_starving_second_query():
    from agent.api.ask_flow import balanced_hits

    groups = [[{"chunk_id": key} for key in keys] for keys in ("abcd", "axy")]
    assert [h["chunk_id"] for h in balanced_hits(groups, 4)] == ["a", "x", "b", "y"]
    assert [h["chunk_id"] for h in balanced_hits([[], groups[0]], 2)] == ["a", "b"]


def test_partial_fallback_preserves_global_numbering(tmp_path):
    from agent.generate import AnswerGenerator

    gen = AnswerGenerator(None, tmp_path / "missing.txt")
    chunks = [{"chunk_id": "a", "text": "无关材料"},
              {"chunk_id": "b", "text": "报销需要提交出差审批单和报销单材料。"}]
    parts = [{"query": "报销需要提交什么材料", "chunk_ids": ["b"]},
             {"query": "缓考需要什么材料", "chunk_ids": []}]
    result = gen._extract_sections(chunks, parts, True)
    assert result["used"] == [2]
    assert "[2]" in result["answer"] and "[1]" not in result["answer"]
    assert "没查到相关规定" in result["answer"]


def test_all_numbers_must_match_each_source():
    problems = verify_citations("1. 申请费5元，30日内提交[1][2][3]。", {
        1: "申请费5元，60日内提交", 2: "申请费，限期内提交", 3: "申请费5.0元，30日内提交",
    })
    assert [p["idx"] for p in problems] == [1, 2]


def test_citations_reject_inverted_obligation_limits_and_scope():
    from retrieval.cite import verify_section

    for statement, source in (
        ("办理校园卡补办需要提交学生证", "办理校园卡补办不需要提交学生证。"),
        ("补助标准为500元", "学生补助标准最高不超过500元。"),
        ("学生可以申请补助", "补助仅适用于研究生，研究生可以申请补助。"),
        ("应在5天内提交申请", "应在5个工作日内提交申请。"),
    ):
        accepted, problems = verify_section(statement + "[1]。", {1: source})
        assert not accepted and problems
