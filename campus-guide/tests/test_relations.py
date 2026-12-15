from datetime import date

from agent.reasoning.conditions import comparisons, expired_window, tier_lines
from retrieval.cite import verify_section

RULES = "成绩认定为85分，条件如下：全国硕士研究生招生考试英语成绩达75分及以上；托福成绩达85分及以上。"


def test_subject_and_outcome():
    for claim in ["托福成绩达75分及以上", "全国硕士研究生招生考试英语成绩达85分及以上"]:
        assert verify_section(claim + "[1]。", {1: RULES})[1]
    assert not verify_section("托福成绩达85分及以上[1]。", {1: RULES})[1]
    assert verify_section("雅园餐厅供应时间为7:00-22:00[1]。", {1: "巧面馆\n供应时间：7:00-22:00"})[1]
    result = comparisons("我考研英语考了75分", RULES, "全国硕士研究生招生考试英语")
    assert len(result) == 1 and "认定为85分" in result[0]
    assert "未达到" in comparisons("托福75分", RULES)[0]
    assert not comparisons("我考了75分", RULES)
    tiers = RULES + "\n成绩认定为75分，条件如下：全国硕士研究生招生考试英语成绩不低于70分。"
    assert comparisons("考研英语75分", tiers, "全国硕士研究生招生考试英语") == result
    assert "认定为75分" in comparisons("考研英语73分", tiers, "全国硕士研究生招生考试英语")[0]
    assert len(tier_lines(tiers)) == 2


def test_period_is_not_cohort():
    today = date(2026, 12, 15)
    assert not expired_window("9月7日—9月11日提交申请", "2026级通知", today)
    assert expired_window("2026年9月7日—9月11日提交申请", "通知", today)
    assert not expired_window("2026年9月7日—9月11日提交申请", "通知", date(2026, 9, 11))


def test_combination_and_exception():
    query = "笔试为73分，面试为55分"
    source = "笔试不低于70分，且面试不低于60分"
    assert "不满足" in comparisons(query, source)[0]
    assert "不满足" not in comparisons(query, source.replace("且", "或"))[0]
    assert not comparisons(query, source + "，其他人员除外")
    assert not comparisons("笔试为73分", source)
