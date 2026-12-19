"""专项题入口：python -m eval.run_special [--limit 2] [--out 结果目录]。

仅从 JSON 读取题目，通过 HTTP 调问答。每题的一次响应分别按简易口径和专项规则评分。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from eval.run_eval import _ask, _is_refused, answer_point_coverage
from eval.scoring_v2 import score_question, summarize

HERE = Path(__file__).resolve().parent
LABELS = {
    "simple_answer": "简易口径：整题要点达标率",
    "answer_correct": "专项口径：整题可答部分达标率",
    "simple_refusal": "简易口径：纯拒答题正确率",
    "pure_refusal": "专项口径：纯拒答题正确率",
    "point_coverage": "专项口径：子项内要点覆盖率",
    "answer_complete": "专项口径：整题答复达标率（含拒答）",
    "subquestion_completion": "专项口径：复合题子项完成率",
    "refusal_accuracy": "专项口径：应拒答子项正确率",
    "false_refusal": "专项口径：有依据子项误拒率（越低越好）",
    "partial_refusal": "专项口径：混合题答复和来源均达标率",
    "multi_source_coverage": "专项口径：多来源文档覆盖率",
    "multi_source_complete": "专项口径：多来源题出处完全匹配率",
    "fully_supported": "专项口径：整题答复和来源均达标率",
}


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)
    topic: str
    anchors: list[str] = []
    points: list[list[str]] = []
    titles: list[str] = []
    refuse: bool = False
    forbid: list[str] = []

    @model_validator(mode="after")
    def validate_labels(self):
        if self.refuse:
            if self.points or self.titles:
                raise ValueError("拒答子项不能要求要点或文档")
        elif not self.points or not self.titles or not all(self.points):
            raise ValueError("可回答子项必须提供文档标题和非空的要点别名组")
        return self


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)
    id: str
    question: str = Field(max_length=500)
    parts: list[Part] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_anchors(self):
        anchors = [a for p in self.parts for a in p.anchors]
        if len(self.parts) > 1 and (not all(p.anchors for p in self.parts) or len(anchors) != len(set(anchors))):
            raise ValueError("复合题每项都需要独立的主题定位词")
        return self


def load_questions(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(payload, list) or not payload:
        raise ValueError("专项题库应为非空 JSON 数组")
    rows = [Question.model_validate(q).model_dump() for q in payload]
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("专项题 ID 不得重复")
    return rows


def compare(question: dict, body: dict) -> dict:
    row = score_question(question, body)
    # 简易口径不识别备选同义词，也不区分子问题。每组第一个表述作为简易口径的标准要点。
    points = '|'.join(group[0] for p in question["parts"] for group in p["points"])
    hit, required, _ = answer_point_coverage(points, body["answer"])
    row["simple"] = {"points_covered": hit, "points_required": required, "refused": _is_refused(body)}
    row["citations"] = [{"idx": c["idx"], "doc_title": c["doc_title"]} for c in body.get("citations", [])]
    return row


def comparison_summary(rows: list[dict]) -> dict:
    stats = summarize(rows)
    valid = [r["simple"] for r in rows if not r.get("error")]
    for name, needs_points in (("simple_answer", True), ("simple_refusal", False)):
        group = [v for v in valid if bool(v["points_required"]) == needs_points]
        hit = sum(v["points_covered"] == v["points_required"] if needs_points else v["refused"] for v in group)
        stats[name] = {"passed": hit, "total": len(group), "rate": round(hit / len(group), 4) if group else None}
    return stats


def report(meta: dict, stats: dict, rows: list[dict]) -> str:
    lines = [
        "# 问答专项评测：同一响应，简易与专项两种口径", "",
        f"{meta['finished_at']} · 共 {len(rows)} 题，失败 {stats['errors']}，模型不可用 {stats['degraded']}。",
        "示例题仅用于回归诊断，不与 30 题基线合并。错误不入分母，模型不可用保留并标记。",
        "简易口径把各别名组首项合并为整题要点，纯拒答题按“没查到”话术或 refused 状态计分；混合题只计可答要点。",
        "专项口径按主题词定位子项，在各自片段匹配数字和同义词；应拒答项需明确表示缺依据且不含禁答信息。",
        "多来源按题内预期标题去重，需在对应子项引用返回的编号。完全匹配另要求没有多余标题。",
        "规则不能替代人工语义判断；省略主题、倒装和否定表述需结合明细复核。", "",
        "| 指标 | 计数 | 比例 |", "|---|---:|---:|",
    ]
    for key, name in LABELS.items():
        metric = stats[key]
        value = f"{metric['rate']:.2%}" if metric['rate'] is not None else "不适用"
        lines.append(f"| {name} | {metric['passed']}/{metric['total']} | {value} |")
    lines.extend(["", "## 逐题诊断", ""])
    for row in rows:
        lines.append(f"### {row['id']}：{row['question']}")
        if row.get("error"):
            lines.append(f"请求失败：{row['error']}\n")
            continue
        old = row["simple"]
        lines.append(f"简易要点 {old['points_covered']}/{old['points_required']}，拒答：{'是' if old['refused'] else '否'}。"
                     f"专项出处：{'匹配' if row['sources_complete'] else '不匹配'}。状态：{row['result_status']}。")
        for p in row["parts"]:
            issues = []
            if p["expect_refuse"] != p["refused"]:
                issues.append("未明确拒答" if p["expect_refuse"] else "误拒")
            for name, values in (("漏答", p["missed"]), ("禁答命中", p["forbidden"]),
                                 ("缺少出处", p["missing_titles"]),
                                 ("多余出处", sorted(set(p["titles"]) - set(p["expected_titles"])))):
                if values:
                    issues.append(name + "：" + "、".join(values))
            lines.append(f"- {p['topic']}：{'；'.join(issues) or '通过'}")
        lines.append("")
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校园百事通：独立 JSON 专项评测")
    parser.add_argument("--questions", type=Path, default=HERE / "special_questions.json")
    parser.add_argument("--out", type=Path, help="专项报告目录，默认在 eval/results/special 下按时间分开")
    parser.add_argument("--api-base", default="http://127.0.0.1:8000")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--sleep", type=float, default=0.3)
    args = parser.parse_args(argv)
    if args.timeout <= 0 or args.retries < 0 or args.sleep < 0 or (args.limit is not None and args.limit < 1):
        parser.error("超时和题数须为正，重试次数和请求间隔不能为负")
    started = datetime.now()
    out = args.out or HERE / "results" / "special" / started.strftime("%Y%m%d_%H%M%S_%f")
    try:
        questions = load_questions(args.questions)[:args.limit]
        digest = hashlib.sha256(args.questions.read_bytes()).hexdigest()
        out.mkdir(parents=True, exist_ok=True)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    rows = []
    base = args.api_base.rstrip("/")
    with httpx.Client(timeout=args.timeout) as client:
        for i, q in enumerate(questions):
            if i:
                time.sleep(args.sleep)
            body = _ask(client, base, q["question"], "qa", retries=args.retries)
            if body.get("error") or not isinstance(body.get("answer"), str) or not body["answer"].strip():
                row = {"id": q["id"], "question": q["question"], "error": body.get("error") or "缺少回答"}
            else:
                row = compare(q, body)
            row.update(result_status=body.get("result_status", "未知"), degraded=body.get("degraded", False),
                       latency_ms=body.get("latency_ms"), retries_attempted=body.get("retries_attempted", 0))
            rows.append(row)
    meta = {"started_at": started.isoformat(), "finished_at": datetime.now().isoformat(), "api_base": base,
            "questions": str(args.questions), "sha256": digest, "limit": args.limit}
    stats = comparison_summary(rows)
    for filename, data in (("special_summary.json", {"run_meta": meta, **stats}), ("special_details.json", rows)):
        (out / filename).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    path = out / "special_report.md"
    path.write_text(report(meta, stats, rows), encoding="utf-8")
    print(f"专项评测 {len(rows)} 题，失败 {stats['errors']}，模型不可用 {stats['degraded']}。报告：{path}")
    return int(bool(stats["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
