"""专项评测的可解释规则。只消费题目和 HTTP 响应，不依赖检索或生成实现。"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

_DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")}
_DIGITS.update({"两": 2, "〇": 0})
_UNITS = {"十": 10, "百": 100, "千": 1000}
_NUMBER = re.compile(r"[零〇一二两三四五六七八九十百千]+")
_REFERENCE = re.compile(r"\[(\d+)\]")
_REFUSAL = re.compile(
    r"没有查到|没查到|查不到|未(?:能)?(?:查到|找到|检索到|查询到|提供|给出|列明|明确|说明|提及|规定|公布|写明|标明)"
    r"|(?:无法|不能|难以)(?:确认|确定|回答|提供|查到|核实|判断|得知|给出)"
    r"|(?:没有|暂无|缺少|缺乏|并无|无)(?:找到|提供|给出|说明|明确|具体|相关|对应|足够|可靠|该项|这方面|记录|依据|规定|资料|信息)"
    r"|没有写明|没写|资料不足|依据不足|不得而知|不清楚|不知道"
)


def _number(match: re.Match[str]) -> str:
    value = match.group()
    if not any(c in _UNITS for c in value):
        return ''.join(str(_DIGITS[c]) for c in value)
    total, digit = 0, None
    for c in value:
        if c in _UNITS:
            total += (1 if digit is None else digit) * _UNITS[c]
            digit = None
        else:
            digit = _DIGITS[c]
    return str(total + (digit or 0))


def normalize_text(text: str) -> str:
    """统一全半角、数字和常见时间单位，移除出处编号，避免把编号当答案。"""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[\s*`“”‘’《》]", "", _REFERENCE.sub("", text))
    text = _NUMBER.sub(_number, text)
    text = re.sub(r"(?<=\d)天", "日", text)
    text = re.sub(r"(?<=\d)分(?!钟|之|数)", "分钟", text)
    return re.sub(r"(?<!\d)0(?=\d:)", "", text)


def is_refused(text: str) -> bool:
    """判断当前子项有无明确的缺依据表述，不拿置信度或空出处替代拒答。"""
    return bool(_REFUSAL.search(normalize_text(text)))


def _contains(text: str, phrase: str) -> bool:
    phrase = normalize_text(phrase)
    if not phrase:
        return False
    left = r"(?<![\d.])" if phrase[0].isdigit() else ""
    right = r"(?!\d|\.\d)" if phrase[-1].isdigit() else ""
    return bool(re.search(left + re.escape(phrase) + right, text))


def _segments(answer: str, parts: list[dict]) -> list[str]:
    """按主题切换而非按问题次序绑定；无明确归属的前言不能替任何子项得分。"""
    if len(parts) == 1:
        return [answer]
    owners = {anchor: i for i, p in enumerate(parts) for anchor in p["anchors"]}
    pattern = re.compile('|'.join(re.escape(a) for a in sorted(owners, key=len, reverse=True)))
    groups = [''] * len(parts)
    current = None
    for clause in re.split(r"(?<=[。！？；，,;\n])", answer):
        start = 0
        matches = list(pattern.finditer(clause))
        for j, marker in enumerate(matches):
            owner = owners[marker.group()]
            if current != owner:
                if j and current is not None:
                    groups[current] += clause[start:marker.start()]
                    start = marker.start()
                current = owner
        if current is not None:
            groups[current] += clause[start:]
    return groups


def score_question(question: dict, body: dict) -> dict[str, Any]:
    """同一要点内别名取或，不同要点取且；文档以正文引用编号和返回标题双重绑定。"""
    answer = body.get("answer") or ""
    citations = {c["idx"]: c["doc_title"] for c in body.get("citations", [])}
    parts = []
    for spec, text in zip(question["parts"], _segments(answer, question["parts"])):
        normalized = normalize_text(text)
        refused = is_refused(text)
        expect_refuse = spec.get("refuse", False)
        points = spec.get("points", [])
        missed = [group[0] for group in points if not any(_contains(normalized, alias) for alias in group)]
        forbidden = [value for value in spec.get("forbid", []) if _contains(normalized, value)]
        expected = set(spec.get("titles", []))
        titles = {citations[i] for i in map(int, _REFERENCE.findall(text)) if i in citations}
        complete = (refused and not forbidden) if expect_refuse else (not refused and not missed)
        parts.append({
            "topic": spec["topic"], "text": text, "expect_refuse": expect_refuse, "refused": refused,
            "complete": complete, "points_required": len(points), "missed": missed, "forbidden": forbidden,
            "titles": sorted(titles), "expected_titles": sorted(expected), "missing_titles": sorted(expected - titles),
        })
    expected = {title for p in parts for title in p["expected_titles"]}
    # 同一题多个子项可能共用一份文档，文档覆盖按标题去重，子项绑定错误另记。
    missing = {title for p in parts for title in p["missing_titles"]}
    cited = set(citations.values())
    return {
        "id": question["id"], "question": question["question"], "answer": answer, "parts": parts,
        "answer_complete": all(p["complete"] for p in parts), "expected_titles": sorted(expected),
        "missing_titles": sorted(missing), "extra_titles": sorted(cited - expected),
        "sources_complete": not missing and cited == expected and all(
            set(p["titles"]) == set(p["expected_titles"]) for p in parts
        ),
    }


def summarize(rows: list[dict]) -> dict[str, Any]:
    """无适用样本时返回 null；网络异常单列，不算作拒答或答错。"""
    valid = [r for r in rows if not r.get("error")]
    parts = [p for row in valid for p in row["parts"]]
    answerable = [p for p in parts if not p["expect_refuse"]]
    refusals = [p for p in parts if p["expect_refuse"]]
    multi = [r for r in valid if len(r["expected_titles"]) > 1]
    compound = [p for r in valid if len(r["parts"]) > 1 for p in r["parts"]]
    mixed = [r for r in valid if len({p["expect_refuse"] for p in r["parts"]}) > 1]
    with_answer = [r for r in valid if any(not p["expect_refuse"] for p in r["parts"])]
    pure_refusals = [r for r in valid if all(p["expect_refuse"] for p in r["parts"])]
    correct = sum(all(p["complete"] for p in r["parts"] if not p["expect_refuse"]) for r in with_answer)

    def ratio(passed: int, total: int) -> dict:
        return {"passed": passed, "total": total, "rate": round(passed / total, 4) if total else None}

    points = sum(p["points_required"] for p in answerable)
    titles = sum(len(r["expected_titles"]) for r in multi)
    return {
        "questions": len(rows), "errors": len(rows) - len(valid),
        "degraded": sum(bool(r.get("degraded")) for r in valid),
        "answer_correct": ratio(correct, len(with_answer)),
        "pure_refusal": ratio(sum(r["answer_complete"] for r in pure_refusals), len(pure_refusals)),
        "point_coverage": ratio(points - sum(len(p["missed"]) for p in answerable), points),
        "answer_complete": ratio(sum(r["answer_complete"] for r in valid), len(valid)),
        "subquestion_completion": ratio(sum(p["complete"] for p in compound), len(compound)),
        "refusal_accuracy": ratio(sum(p["complete"] for p in refusals), len(refusals)),
        "false_refusal": ratio(sum(p["refused"] for p in answerable), len(answerable)),
        "partial_refusal": ratio(sum(r["answer_complete"] and r["sources_complete"] for r in mixed), len(mixed)),
        "multi_source_coverage": ratio(titles - sum(len(r["missing_titles"]) for r in multi), titles),
        "multi_source_complete": ratio(sum(r["sources_complete"] for r in multi), len(multi)),
        "fully_supported": ratio(sum(r["answer_complete"] and r["sources_complete"] for r in valid), len(valid)),
    }
