# -*- coding: utf-8 -*-
"""问答新模块单元测试：证据簿、工具、历史、逐句流、核验与拦截。"""
from __future__ import annotations

import json

from agent.qa import guard, history
from agent.qa.evidence import EvidenceBook
from agent.qa.refs import normalize_refs
from agent.qa.stream import SentenceStream
from agent.qa.tools import ToolRunner, tool_schemas
from retrieval.cite import check_sentence
from retrieval.document_view import Passage


def test_normalize_refs_variants_and_non_refs():
    assert normalize_refs("办理需20元[citation：1]。") == "办理需20元[1]。"
    assert normalize_refs("材料齐全[引用: 16]") == "材料齐全[16]"
    assert normalize_refs("见【1】和[1,2]、[1、3]") == "见[1]和[1][2][1][3]"
    assert normalize_refs("[Ref 2]与[SOURCE：4]") == "[2]与[4]"
    assert normalize_refs("【追问】问题1｜问题2") == "【追问】问题1｜问题2"
    assert normalize_refs("[文字](https://x)") == "[文字](https://x)"
    assert normalize_refs("[1](https://x)") == "[1](https://x)"


def hit(i: int, text: str = "", score: float = 0.8, doc: str = "d1") -> dict:
    return {"chunk_id": f"c{i}", "doc_id": doc, "doc_title": f"制度{i}", "section_path": f"第{i}章",
            "page": 1, "score": score, "source_url": "http://x/1", "text": text or f"第{i}块正文，限3个工作日。"}


class FakeReader:
    def __init__(self, table: dict[str, list[dict]]) -> None:
        self.table, self.calls = table, []

    def expand(self, doc_id, anchors, queries, mode):
        self.calls.append(mode)
        return [Passage(h, 1) for h in self.table.get(mode, [])]


class FakeService:
    def __init__(self, hits, reader=None) -> None:
        self.hits, self.reader, self.queries = hits, reader, []

    def search(self, query, top_k=8):
        self.queries.append((query, top_k))
        return list(self.hits)


# ---- EvidenceBook ----
def test_book_dedup_limit_and_citations():
    book = EvidenceBook(limit=2)
    assert book.add(hit(1)) == 1
    assert book.add(hit(2)) == 2
    assert book.add(hit(1)) == 1
    assert book.add(hit(3)) is None
    assert len(book) == 2 and 2 in book and 3 not in book
    assert [h["chunk_id"] for h in book.hits()] == ["c1", "c2"]
    assert book.numbers_for(["c2", "zz"]) == [2]
    assert book.text(1).startswith("第1块")
    cites = book.citations([2, 1, 9])
    assert [c["idx"] for c in cites] == [1, 2]
    assert {"idx", "chunk_id", "doc_id", "doc_title", "section_path", "page", "snippet", "source_url"} <= set(cites[0])


# ---- ToolRunner ----
def test_schemas_toggle():
    names = [t["function"]["name"] for t in tool_schemas(allow_ask=False)]
    assert names == ["search_policy", "read_document"]


def test_search_format_filter_and_duplicate():
    book = EvidenceBook()
    service = FakeService([hit(1), hit(2, score=0.01), hit(3, text="  ")])
    runner = ToolRunner(service, book)
    result = runner.run("search_policy", json.dumps({"query": " 补办校园卡 "}))
    assert result.content.startswith("以下为检索到的资料原文")
    assert "[1]《制度1》第1章" in result.content
    assert "制度2" not in result.content
    assert result.new_refs == [1] and len(book) == 1
    assert result.trace == {"tool": "search_policy", "query": "补办校园卡"}
    assert service.queries == [("补办校园卡", 8)]
    again = runner.run("search_policy", json.dumps({"query": "补办 校园卡"}))
    assert "已执行" in again.content and "1" in again.content
    assert len(service.queries) == 1


def test_search_empty():
    runner = ToolRunner(FakeService([hit(1, score=0.0)]), EvidenceBook())
    assert "未检索到相关资料" in runner.run("search_policy", '{"query":"x"}').content


def test_read_document_invalid_ref_and_fallback():
    reader = FakeReader({"neighbors": [hit(1), hit(2, doc="d1")]})
    book = EvidenceBook()
    runner = ToolRunner(FakeService([hit(1)], reader), book)
    assert "不存在" in runner.run("read_document", '{"ref":5,"scope":"section"}').content
    runner.run("search_policy", '{"query":"a"}')
    result = runner.run("read_document", '{"ref":1,"scope":"document"}')
    assert reader.calls == ["document", "section", "neighbors"]
    assert "已在前文列出" in result.content and "[2]《制度2》" in result.content
    assert result.new_refs == [2] and result.trace == {"tool": "read_document", "ref": 1}


def test_bad_json_unknown_and_limit():
    runner = ToolRunner(FakeService([hit(1)]), EvidenceBook(), max_calls=1)
    assert "JSON" in runner.run("search_policy", "{bad").content
    assert "校验失败" in runner.run("search_policy", '{"query":"x","extra":1}').content
    assert "校验失败" in runner.run("search_policy", '{"query":"' + "字" * 101 + '"}').content
    assert "未知工具" in runner.run("drop_table", "{}").content
    assert runner.run("search_policy", '{"query":"a"}').new_refs == [1]
    assert "上限" in runner.run("search_policy", '{"query":"b"}').content


def test_ask_user():
    runner = ToolRunner(FakeService([]), EvidenceBook())
    result = runner.run("ask_user", json.dumps({"question": "哪个校区？", "options": ["东校区", " ", "西校区"]}))
    assert result.clarification == {"question": "哪个校区？", "options": ["东校区", "西校区"]}
    assert "校验失败" in runner.run("ask_user", '{"question":"q","options":["1","2","3","4","5","6"]}').content


# ---- history ----
def test_normalize_truncate_and_clean():
    items = [{"role": "user", "content": "q1"},
             {"role": "assistant", "content": "答案[1]。" + "字" * 500 + "\n【追问】a｜b"},
             {"role": "user", "content": "q2"},
             {"role": "assistant", "content": "好的[2]\n【向导】m1"}]
    out = history.normalize(items, max_turns=4, max_chars=3000)
    assert [m["role"] for m in out] == ["user", "assistant", "user", "assistant"]
    assert "[1]" not in out[1]["content"] and "追问" not in out[1]["content"] and len(out[1]["content"]) <= 400
    assert out[3]["content"] == "好的"
    assert len(history.normalize(items, max_turns=1, max_chars=3000)) == 2
    tight = history.normalize(items, max_turns=4, max_chars=3)
    assert tight == [{"role": "assistant", "content": "好的"}]


def test_clarify_streak_and_direct():
    turns = [history.HistoryTurn(role="assistant", content="a", status="answered"),
             history.HistoryTurn(role="user", content="u"),
             history.HistoryTurn(role="assistant", content="b", status="clarify"),
             history.HistoryTurn(role="user", content="u"),
             history.HistoryTurn(role="assistant", content="c", status="clarify"),
             history.HistoryTurn(role="user", content="u")]
    assert history.clarify_streak(turns) == 2
    assert history.clarify_streak(turns[:2]) == 0
    assert history.wants_direct("直接告诉我") and not history.wants_direct("补办校园卡")


# ---- SentenceStream ----
def run_stream(chunks):
    s = SentenceStream()
    out = []
    for c in chunks:
        out += s.feed(c)
    out += s.flush()
    return s, out


def test_stream_split_across_chunks_and_refs():
    s, out = run_stream(["补办需3个工", "作日。[1]第二句在", "此[2]。第三句！"])
    assert [x.strip() for x in out] == ["补办需3个工作日。[1]", "第二句在此[2]。", "第三句！"]
    assert "".join(out) == "补办需3个工作日。[1]第二句在此[2]。第三句！"


def test_stream_table_list_and_lossless():
    text = "## 标题\n先说结论。再说细节[1]。\n\n| 项目 | 费用 |\n| --- | 5元。 |\n- 列表项。含句号。\n1. 第一步。第二步\n结尾。\n"
    for size in (1, 3, 7, 1000):
        _, out = run_stream([text[i:i + size] for i in range(0, len(text), size)])
        assert "".join(out).strip() == text.strip()
        assert any(x.strip() == "| 项目 | 费用 |" for x in out)
        assert any(x.strip() == "| --- | 5元。 |" for x in out)
        assert any(x.strip() == "- 列表项。含句号。" for x in out)
        assert any(x.strip() == "1. 第一步。第二步" for x in out)


def test_stream_tail_across_chunks():
    s, out = run_stream(["答案[1]。\n【追", "问】问题一｜问题二|", "问题三｜问题四\n【向", "导】card_replace\n"])
    assert [x.strip() for x in out] == ["答案[1]。"]
    assert s.followups == ["问题一", "问题二", "问题三"]
    assert s.guide_id == "card_replace"


def test_stream_tail_without_newline():
    s, out = run_stream(["好。\n【追问】甲｜乙"])
    assert [x.strip() for x in out] == ["好。"] and s.followups == ["甲", "乙"]


# ---- check_sentence ----
SRC = {1: "补办校园卡须在3个工作日内完成，工本费10元。", 2: "咨询电话无数字。"}


def test_check_numbers_and_refs():
    assert check_sentence("通常三个工作日内完成[1]。", SRC).verified
    bad = check_sentence("工本费5元[1]。", SRC)
    assert not bad.verified and bad.reason == "数字与出处不一致" and bad.refs == [1]
    assert check_sentence("工本费10元[1]。", SRC).verified
    invalid = check_sentence("请联系办公室[9]。", SRC)
    assert not invalid.verified and invalid.reason == "引用编号无效" and invalid.text == "请联系办公室。" and invalid.refs == []
    missing = check_sentence("需要3个工作日。", SRC)
    assert not missing.verified and missing.reason == "缺少出处"
    assert check_sentence("建议你先带好证件。", SRC).verified
    assert check_sentence("可以联系学院[2]。", SRC).refs == [2]


def test_check_ignores_ordinals():
    assert check_sentence("1. 先提交申请[1]", SRC).verified
    assert check_sentence("- 第一步，提交申请[1]", SRC).verified
    assert check_sentence("| 补办 | 10元 [1] |", SRC).verified


# ---- guard ----
def test_guard():
    assert guard.blocked("我的密码是abc123")
    assert guard.blocked("帮我代考")
    assert not guard.blocked("补办校园卡怎么办")
    assert guard.BLOCKED_ANSWER


def test_check_isolated_chinese_digits_not_facts():
    assert check_sentence("我是校园百事通，可以问我办事流程。", SRC).verified
    assert check_sentence("一站式服务大厅可办理。", SRC).verified
    assert check_sentence("通常三个工作日内完成[1]。", SRC).verified
    assert not check_sentence("二十元工本费[1]。", SRC).verified


# ---- 审查问题回归 ----
def test_normalize_drops_blocked_user_turn_and_reply():
    items = [{"role": "user", "content": "我的密码是abc12345"},
             {"role": "assistant", "content": guard.BLOCKED_ANSWER},
             {"role": "user", "content": "补办校园卡"},
             {"role": "assistant", "content": "到服务大厅。"}]
    out = history.normalize(items, max_turns=4, max_chars=3000)
    assert out == [{"role": "user", "content": "补办校园卡"}, {"role": "assistant", "content": "到服务大厅。"}]
    # 被拦截的是最后一问时，其后没有助手轮，不误删后续内容
    assert history.normalize(items[:1], max_turns=4, max_chars=3000) == []


def test_wants_direct_is_narrow():
    assert not history.wants_direct("全部材料有哪些")
    assert not history.wants_direct("完整的办理流程是什么")
    for text in ("直接回答", "直接说吧", "别问了", "不用问了", "都可以", "随便", "不清楚", "我不知道"):
        assert history.wants_direct(text), text


def test_stream_tail_mid_line():
    for chunks in (["办理需要20元[1]。【追问】a｜b\n"], list("办理需要20元[1]。【追问】a｜b\n"),
                   list("办理需要20元[1]。【追问】a｜b")):
        s, out = run_stream(chunks)
        assert [x.strip() for x in out] == ["办理需要20元[1]。"], chunks
        assert s.followups == ["a", "b"]
    s, out = run_stream(list("好的。【向导】card_replace"))
    assert [x.strip() for x in out] == ["好的。"] and s.guide_id == "card_replace"


def test_stream_partial_marker_not_pushed_early():
    s = SentenceStream()
    assert s.feed("办理需要20元[1]。") == []  # 句末后面可能还有引用
    assert s.feed("【") == []  # 可能是尾注前缀，暂缓
    assert [x.strip() for x in s.feed("追问】x")] == ["办理需要20元[1]。"]  # 标记确认后，前面的正文才推送
    assert s.flush() == []
    assert s.followups == ["x"]
    # 普通的“【注意】”不是尾注，应作为正文输出
    _, out = run_stream(list("先说结论。【注意】材料齐全。"))
    assert "".join(out) == "先说结论。【注意】材料齐全。"


def test_check_thousands_separator():
    assert check_sentence("奖学金5000元[1]。", {1: "奖学金为5,000元。"}).verified
    assert check_sentence("奖学金5,000元[1]。", {1: "奖学金为5000元。"}).verified
    assert not check_sentence("奖学金6000元[1]。", {1: "奖学金为5,000元。"}).verified


def test_check_date_formats():
    src = {1: "报到时间为2025年9月1日。"}
    assert check_sentence("请于2025-09-01报到[1]。", src).verified
    assert check_sentence("请于2025/9/1报到[1]。", src).verified
    assert check_sentence("请于2025年09月01日报到[1]。", src).verified
    assert check_sentence("请于2025年9月1日报到[1]。", {1: "报到时间为2025-09-01。"}).verified
    assert not check_sentence("请于2025-09-02报到[1]。", src).verified
    assert not check_sentence("请于2025年10月1日报到[1]。", src).verified


def test_import_without_circular_dependency():
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    for module in ("agent.sop.generation", "agent.qa.response", "agent.qa.engine"):
        done = subprocess.run([sys.executable, "-c", f"import {module}"], cwd=root,
                              capture_output=True, text=True)
        assert done.returncode == 0, f"{module}: {done.stderr[-500:]}"
