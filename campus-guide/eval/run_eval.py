# -*- coding: utf-8 -*-
"""评测入口。

同一套题、同一个裁判，跑三组对照与消融实验，指标写入 results 目录。

本脚本只通过 HTTP 调 `/api/ask`，不 import 任何业务模块。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

import config

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "eval" / "report.md"
ANSWER_COVERAGE_THRESHOLD = 0.6

MODE_LABELS: dict[str | None, str] = {
    None: "完整系统",
    "no_retrieval": "无检索直答",
    "no_cite": "有材料无引用",
    "vector_only": "仅向量召回",
    "bm25_only": "仅BM25召回",
    "no_rrf": "关闭RRF",
    "no_rerank": "关闭重排",
}
COMPARE_RAG: list[str | None] = [None, "no_retrieval", "no_cite"]
COMPARE_RECALL: list[str | None] = [None, "bm25_only", "vector_only"]
ABLATION: list[str | None] = [None, "no_rrf", "no_rerank", "no_cite"]

_CN_PUNCT = re.compile(r"[\s，。、；：！？“”‘’（）《》,.;:!?()\[\]【】\-—·…]")


def _slug(mode: str | None) -> str:
    return mode or "full"


def _load_questions(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"评测集不存在：{path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    required = {
        "question_id", "question", "answer", "source_doc_id",
        "source_page", "question_type", "allow_refuse", "difficulty", "matter_id",
    }
    missing = required - set(rows[0].keys() if rows else [])
    if missing:
        raise ValueError(f"评测集缺少列：{', '.join(sorted(missing))}")
    return rows


def _tokens(text: str) -> set[str]:
    """分词；jieba 不可用时退化为字符切分。"""
    text = _CN_PUNCT.sub(" ", text or "")
    try:
        import jieba  # type: ignore[import-not-found]

        return {token.strip() for token in jieba.lcut(text) if token.strip() and len(token.strip()) > 1}
    except Exception:  # noqa: BLE001
        return {char for char in text if char.strip()}


def answer_coverage(standard: str, answer: str) -> float:
    """标准答案要点在回答中的覆盖比例。"""
    standard_tokens = _tokens(standard)
    if not standard_tokens:
        return 0.0
    answer_tokens = _tokens(answer)
    return len(standard_tokens & answer_tokens) / len(standard_tokens)


REFUSE_MARKER = "没查到相关规定"
EXTRACTIVE_MARKERS = ("我查到这些内容", "我查到这条")


def _is_refused(body: dict[str, Any]) -> bool:
    """按回答文本判断是否拒答。

    只看 `confidence=low` 且无引用会把“无检索直答”误判成拒答，
    因此以提示词约定的拒答话术为准。
    """
    return REFUSE_MARKER in (body.get("answer") or "")


def _looks_degraded(body: dict[str, Any], mode: str | None) -> bool:
    """判断回答是否走了抽取式兜底（大模型调用失败）。

    仅用于评测：抽取式模板有明显前缀；`no_retrieval` 组没有材料，
    兜底只会返回拒答话术，同样视为降级。
    """
    answer = body.get("answer") or ""
    if any(answer.startswith(marker) for marker in EXTRACTIVE_MARKERS):
        return True
    return mode == "no_retrieval" and REFUSE_MARKER in answer


def _ask(
    client: httpx.Client,
    api_base: str,
    question: str,
    mode: str | None,
    retries: int = 2,
    retry_wait: float = 2.0,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"query": question, "stream": False}
    if mode:
        payload["ablation"] = mode
    last: dict[str, Any] = {}
    for attempt in range(retries + 1):
        started = time.perf_counter()
        try:
            response = client.post(f"{api_base}/api/ask", json=payload)
            latency = int((time.perf_counter() - started) * 1000)
            if response.status_code != 200:
                last = {"error": f"HTTP {response.status_code}", "latency_ms": latency}
            else:
                body = response.json()
                body["latency_ms"] = body.get("latency_ms") or latency
                if not _looks_degraded(body, mode):
                    return body
                last = body
                last["degraded"] = True
        except (httpx.HTTPError, ValueError) as exc:
            last = {"error": f"{type(exc).__name__}: {exc}", "latency_ms": int((time.perf_counter() - started) * 1000)}
        if attempt < retries:
            time.sleep(retry_wait)
    last.setdefault("degraded", True)
    return last


def _mode_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    if not total:
        return {
            "questions": 0, "answered": 0,
            "answer_questions": 0, "refuse_questions": 0,
            "cite_hit_rate": 0.0, "answer_correct_rate": 0.0,
            "refuse_correct_rate": 0.0, "citation_pass_rate": 0.0,
            "avg_latency_ms": 0, "p50_latency_ms": 0,
        }
    cite_rows = [row for row in rows if row["source_doc_id"]]
    cite_hits = [
        row for row in cite_rows
        if any(citation.get("doc_id") == row["source_doc_id"] for citation in row.get("citations", []))
    ]
    answer_rows = [row for row in rows if not row["is_refuse"]]
    answer_correct = [row for row in answer_rows if row["coverage"] >= ANSWER_COVERAGE_THRESHOLD]
    refuse_rows = [row for row in rows if row["is_refuse"]]
    refuse_correct = [row for row in refuse_rows if row["refused"]]
    no_problems = [row for row in rows if not row.get("problems")]
    latencies = [row["latency_ms"] for row in rows if row.get("latency_ms")]
    return {
        "questions": total,
        "answered": sum(1 for row in rows if not row["refused"]),
        "answer_questions": len(answer_rows),
        "refuse_questions": len(refuse_rows),
        "cite_hit_rate": round(len(cite_hits) / len(cite_rows), 4) if cite_rows else 0.0,
        "answer_correct_rate": round(len(answer_correct) / len(answer_rows), 4) if answer_rows else 0.0,
        "refuse_correct_rate": round(len(refuse_correct) / len(refuse_rows), 4) if refuse_rows else 0.0,
        "citation_pass_rate": round(len(no_problems) / total, 4),
        "avg_latency_ms": int(statistics.mean(latencies)) if latencies else 0,
        "p50_latency_ms": int(statistics.median(latencies)) if latencies else 0,
    }


def _write_per_question(path: Path, rows: list[dict[str, Any]]) -> None:
    columns = [
        "mode", "question_id", "question_type", "difficulty", "question",
        "answer", "standard_answer", "coverage", "cite_hit", "refused",
        "confidence", "citation_count", "problem_count", "latency_ms", "degraded", "error",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "mode": row["mode"],
                "question_id": row["question_id"],
                "question_type": row["question_type"],
                "difficulty": row["difficulty"],
                "question": row["question"],
                "answer": (row.get("answer") or "").replace("\n", " "),
                "standard_answer": row["standard_answer"],
                "coverage": f"{row['coverage']:.2f}",
                "cite_hit": "1" if row["cite_hit"] else "0",
                "refused": "1" if row["refused"] else "0",
                "confidence": row.get("confidence", ""),
                "citation_count": len(row.get("citations", [])),
                "problem_count": len(row.get("problems", [])),
                "latency_ms": row.get("latency_ms", 0),
                "degraded": "1" if row.get("degraded") else "0",
                "error": row.get("error", ""),
            })


def _table(metrics: list[dict[str, Any]]) -> str:
    lines = [
        "| 组别 | 题数 | 出处命中率 | 答案正确率 | 拒答正确率 | 引用校验通过率 | 平均延迟 |",
        "|---|---|---|---|---|---|---|",
    ]
    for item in metrics:
        answer_rate = f"{item['answer_correct_rate']:.2%}" if item.get("answer_questions") else "—"
        refuse_rate = f"{item['refuse_correct_rate']:.2%}" if item.get("refuse_questions") else "—"
        lines.append(
            f"| {item['label']} | {item['questions']} | {item['cite_hit_rate']:.2%} | "
            f"{answer_rate} | {refuse_rate} | "
            f"{item['citation_pass_rate']:.2%} | {item['avg_latency_ms']} ms |"
        )
    return "\n".join(lines)


def _failure_lines(rows: list[dict[str, Any]], limit: int = 10) -> str:
    failures = [
        row for row in rows
        if row["mode"] is None and (row.get("error") or (not row["is_refuse"] and row["coverage"] < ANSWER_COVERAGE_THRESHOLD) or (row["is_refuse"] and not row["refused"]))
    ]
    if not failures:
        return "完整系统组没有失败案例。"
    lines = ["| 题目 | 类型 | 覆盖率 | 失败原因 |", "|---|---|---|---|"]
    for row in failures[:limit]:
        if row.get("error"):
            reason = f"请求失败：{row['error']}"
        elif row["is_refuse"]:
            reason = "应拒答但给出了回答"
        else:
            reason = "答案要点覆盖不足"
        lines.append(f"| {row['question']} | {row['question_type']} | {row['coverage']:.2f} | {reason} |")
    return "\n".join(lines)


def _pct(value: float) -> str:
    return f"{value * 100:.1f}"


def _display_path(path_value: str) -> str:
    """报告里优先显示相对项目根目录的路径。"""
    path = Path(path_value)
    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path)


def _write_report(
    path: Path,
    metrics: dict[str, list[dict[str, Any]]],
    rows: list[dict[str, Any]],
    meta: dict[str, Any],
) -> None:
    full = next((item for item in metrics["compare_rag"] if item["mode"] == ""), None)
    no_retrieval = next((item for item in metrics["compare_rag"] if item["mode"] == "no_retrieval"), None)
    no_cite = next((item for item in metrics["compare_rag"] if item["mode"] == "no_cite"), None)
    conclusion: list[str] = []
    if full and no_retrieval:
        diff = (full["answer_correct_rate"] - no_retrieval["answer_correct_rate"]) * 100
        conclusion.append(
            f"完整系统答案正确率为 {_pct(full['answer_correct_rate'])}%，"
            f"无检索直答为 {_pct(no_retrieval['answer_correct_rate'])}%，"
            f"{'高出' if diff >= 0 else '低了'} {abs(diff):.1f} 个百分点。"
        )
        conclusion.append(
            f"完整系统出处命中率为 {_pct(full['cite_hit_rate'])}%，"
            f"无检索直答为 {_pct(no_retrieval['cite_hit_rate'])}%。"
        )
    if full and no_cite:
        conclusion.append(
            f"关闭引用校验后引用校验通过率为 {_pct(no_cite['citation_pass_rate'])}%，"
            f"完整系统为 {_pct(full['citation_pass_rate'])}%。"
        )
    conclusion.append(
        f"本批评测共 {meta['question_count']} 题，"
        f"耗时 {meta['duration_seconds']} 秒，模型 {meta.get('model') or '未知'}。"
    )
    path.write_text(
        "\n".join([
            "# 评测报告",
            "",
            f"> 本文件由 `eval/run_eval.py` 于 {meta['finished_at']} 自动生成；"
            "数值来自 `eval/results/` 的原始记录。",
            "> 评测集基于项目内 3 篇示例文档，属于基线评测，正式校园资料到位后需重新出题。",
            "",
            "## 一、评测方法",
            "",
            f"- 数据集：`{_display_path(meta['questions_path'])}`，共 {meta['question_count']} 题"
            f"（single_hop {meta['type_counts'].get('single_hop', 0)}、"
            f"cross_doc {meta['type_counts'].get('cross_doc', 0)}、"
            f"procedure {meta['type_counts'].get('procedure', 0)}、"
            f"refuse {meta['type_counts'].get('refuse', 0)}）。",
            f"- 后端：`{meta['api_base']}`，知识库 {meta.get('docs', '—')} 篇 / {meta.get('chunks', '—')} 块。",
            "- 判定方式：纯规则指标，不调用模型判分。",
            f"- 出处命中：回答引用中包含标准 `doc_id`；答案正确：标准答案分词覆盖率 ≥ {ANSWER_COVERAGE_THRESHOLD}；"
            "拒答正确：回答包含约定的拒答话术；引用校验通过：该题没有校验问题。",
            "- 重复运行可能因大模型采样产生小幅波动。",
            (f"- [WARNING] {meta['degraded_answers']} answers degraded to extractive, "
             "metrics may be lower. Check network/API quota." if meta.get("degraded_answers") else
             "- 本次所有回答均由大模型生成，未触发抽取式降级。"),
            "",
            "## 二、三组对照",
            "",
            "### 2.1 有检索 / 无检索 / 有材料无引用",
            "",
            _table(metrics["compare_rag"]),
            "",
            "### 2.2 混合召回 / 仅BM25 / 仅向量",
            "",
            _table(metrics["compare_recall"]),
            "",
            "## 三、消融实验",
            "",
            _table(metrics["ablation"]),
            "",
            "## 四、失败案例",
            "",
            _failure_lines(rows),
            "",
            "## 五、结论",
            "",
            "\n".join(f"- {line}" for line in conclusion),
            "",
        ]),
        encoding="utf-8",
    )


def run_eval(
    api_base: str,
    questions_path: Path,
    out_dir: Path,
    mode: str = "compare",
    limit: int | None = None,
    only_mode: str | None = None,
    timeout: float = 120.0,
    retries: int = 2,
    sleep_between: float = 0.3,
) -> dict[str, Any]:
    """跑评测并写出逐题明细、汇总、元信息与报告。

    Args:
        api_base: 后端基地址。
        questions_path: 评测集 CSV 路径。
        out_dir: 结果输出目录。
        mode: all（全部组）、compare（两组对照）或 ablation（消融）。
        limit: 只跑前 N 题，用于冒烟。
        only_mode: 只跑指定模式，取值 full 或 ABLATION 名称。
        timeout: 单次请求超时秒数。
        retries: 检测到抽取式降级时的重试次数。
        sleep_between: 两次请求之间的间隔秒数，降低模型服务限流概率。

    Returns:
        写出的汇总字典。
    """
    if only_mode and only_mode != "full" and only_mode not in MODE_LABELS:
        raise ValueError(f"未知的 --only-mode：{only_mode}")
    questions = _load_questions(questions_path)
    if limit:
        questions = questions[:limit]

    if only_mode and only_mode != "full":
        modes: list[str | None] = [only_mode]
    elif only_mode == "full":
        modes = [None]
    elif mode == "ablation":
        modes = ABLATION
    elif mode == "all":
        modes = COMPARE_RAG + COMPARE_RECALL + ABLATION
    else:
        modes = COMPARE_RAG + COMPARE_RECALL
    unique_modes: list[str | None] = []
    for item in modes:
        if item not in unique_modes:
            unique_modes.append(item)

    started_at = datetime.now()
    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=timeout) as client:
        for ablation in unique_modes:
            for question in questions:
                body = _ask(client, api_base, question["question"], ablation, retries=retries, retry_wait=2.0)
                if sleep_between:
                    time.sleep(sleep_between)
                answer = body.get("answer") or ""
                is_refuse = question["question_type"] == "refuse"
                coverage = answer_coverage(question["answer"], answer) if not is_refuse else 0.0
                citations = body.get("citations") or []
                rows.append({
                    "mode": ablation,
                    "question_id": question["question_id"],
                    "question_type": question["question_type"],
                    "difficulty": question.get("difficulty", ""),
                    "question": question["question"],
                    "standard_answer": question["answer"],
                    "source_doc_id": question["source_doc_id"],
                    "answer": answer,
                    "coverage": round(coverage, 4),
                    "cite_hit": any(c.get("doc_id") == question["source_doc_id"] for c in citations)
                    if question["source_doc_id"] else False,
                    "is_refuse": is_refuse,
                    "refused": _is_refused(body),
                    "confidence": (body.get("confidence") or {}).get("level", ""),
                    "citations": citations,
                    "problems": body.get("problems") or [],
                    "latency_ms": body.get("latency_ms", 0),
                    "error": body.get("error", ""),
                    "degraded": bool(body.get("degraded")),
                })

    metrics: dict[str, list[dict[str, Any]]] = {}
    for group, group_modes in (
        ("compare_rag", COMPARE_RAG),
        ("compare_recall", COMPARE_RECALL),
        ("ablation", ABLATION),
    ):
        metrics[group] = [
            {
                "mode": item or "",
                "label": MODE_LABELS[item],
                **_mode_metrics([row for row in rows if row["mode"] == item]),
            }
            for item in group_modes
            if item in unique_modes
        ]

    finished_at = datetime.now()
    question_count = len(questions)
    type_counts: dict[str, int] = {}
    for question in questions:
        key = question["question_type"]
        type_counts[key] = type_counts.get(key, 0) + 1

    stats: dict[str, Any] = {}
    try:
        response = httpx.get(f"{api_base}/api/stats", timeout=10)
        if response.status_code == 200:
            stats = response.json()
    except httpx.HTTPError:
        stats = {}

    meta = {
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": finished_at.isoformat(timespec="seconds"),
        "duration_seconds": int((finished_at - started_at).total_seconds()),
        "api_base": api_base,
        "questions_path": str(questions_path),
        "questions_sha256": hashlib.sha256(questions_path.read_bytes()).hexdigest()[:16],
        "limit": limit,
        "modes": unique_modes,
        "question_count": question_count,
        "type_counts": type_counts,
        "docs": stats.get("docs"),
        "chunks": stats.get("chunks"),
        "model": stats.get("model"),
        "python": sys.version.split()[0],
        "degraded_answers": sum(1 for row in rows if row.get("degraded")),
        "retries": retries,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "per_question.csv").parent.mkdir(parents=True, exist_ok=True)
    _write_per_question(out_dir / "per_question.csv", rows)
    (out_dir / "run_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary = {
        "generated_at": meta["finished_at"],
        "total_questions": question_count,
        "run_meta": meta,
        **metrics,
    }
    # 只跑了部分组时，保留上一次完整汇总中未覆盖的组，便于看板一次展示全部结果
    previous_path = out_dir / "summary.json"
    if limit is None and only_mode is None and mode != "all" and previous_path.exists():
        try:
            previous = json.loads(previous_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            previous = {}
        for group in ("compare_rag", "compare_recall", "ablation"):
            if not summary.get(group) and previous.get(group):
                summary[group] = previous[group]
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    _write_report(REPORT_PATH, metrics, rows, meta)
    return summary


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="校园百事通：评测脚本")
    parser.add_argument("--api-base", default="http://127.0.0.1:8000")
    default_questions = config.eval_path()
    if not default_questions.is_absolute():
        default_questions = ROOT / default_questions
    parser.add_argument("--questions", type=Path, default=default_questions)
    parser.add_argument("--out", type=Path, default=ROOT / "eval/results")
    parser.add_argument("--mode", choices=("all", "compare", "ablation"), default="all")
    parser.add_argument("--limit", type=int, default=None, help="只跑前 N 题")
    parser.add_argument(
        "--only-mode",
        default=None,
        help="只跑一个模式：full / no_retrieval / no_cite / vector_only / bm25_only / no_rrf / no_rerank",
    )
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--retries", type=int, default=2, help="检测到降级回答时的重试次数")
    parser.add_argument("--sleep", type=float, default=0.3, help="请求间隔秒数")
    args = parser.parse_args(argv)

    try:
        summary = run_eval(
            api_base=args.api_base.rstrip("/"),
            questions_path=args.questions,
            out_dir=args.out,
            mode=args.mode,
            limit=args.limit,
            only_mode=args.only_mode,
            timeout=args.timeout,
            retries=args.retries,
            sleep_between=args.sleep,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(exc)
        return 2

    printed: set[str] = set()
    for group in ("compare_rag", "compare_recall", "ablation"):
        for item in summary.get(group, []):
            if item["mode"] in printed:
                continue
            printed.add(item["mode"])
            print(
                f"{item['label']:<12} 题数 {item['questions']:>3} "
                f"出处命中 {item['cite_hit_rate']:.2%} "
                f"答案正确 {item['answer_correct_rate']:.2%} "
                f"拒答正确 {item['refuse_correct_rate']:.2%} "
                f"平均延迟 {item['avg_latency_ms']} ms"
            )
    degraded = summary.get("run_meta", {}).get("degraded_answers", 0)
    if degraded:
        print(f"[WARNING] {degraded} answers degraded to extractive mode, metrics may be lower.")
    print(f"Results written to {args.out}, report at {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
