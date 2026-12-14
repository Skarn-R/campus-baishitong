"""模型分片的事项和句子边界测试。"""
from agent.stream_parser import SectionSentenceParser


def test_marker_and_citation_can_be_split_across_chunks():
    parser = SectionSentenceParser(["t1", "t2"])
    assert parser.feed("<t") == []
    assert parser.feed("1>补办校园卡须携带身份证") == []
    assert parser.feed("原件[1]") == []
    assert parser.feed("。办理地点为卡务中心[1]。<t2>") == [
        ("t1", "补办校园卡须携带身份证原件[1]。"),
        ("t1", "办理地点为卡务中心[1]。"),
    ]
    assert parser.feed("缓考申请须在考试前提出[2]。", final=True) == [
        ("t2", "缓考申请须在考试前提出[2]。"),
    ]


def test_incomplete_sentence_is_not_published():
    parser = SectionSentenceParser(["t1"])
    parser.feed("<t1>补卡须本人携带身份证")
    assert parser.feed("原件", final=True) == []
    assert parser.incomplete


def test_postfix_citation_and_closing_marker_across_chunks():
    parser = SectionSentenceParser(["t1"])
    assert parser.feed("<") == []
    assert parser.feed("t1>补卡须携带身份证。") == []
    assert parser.feed(" [") == []
    assert parser.feed("1]</t") == [("t1", "补卡须携带身份证。 [1]")]
    assert parser.feed("1>", final=True) == []
    assert not parser.incomplete


def test_unknown_and_duplicate_sections_do_not_contribute_sentences():
    parser = SectionSentenceParser(["t1", "t2"])
    assert parser.feed("<t1>甲[1]。<t9>乙[2]。<t1>丙[1]。<t2>丁[2]。", final=True) == [
        ("t1", "甲[1]。"), ("t2", "丁[2]。"),
    ]
    assert parser.incomplete


def test_overlong_unfinished_sentence_is_discarded():
    parser = SectionSentenceParser(["t1"])
    assert parser.feed("<t1>" + "甲" * 9000) == []
    assert parser.feed("乙[1]。", final=True) == []
    assert parser.incomplete
