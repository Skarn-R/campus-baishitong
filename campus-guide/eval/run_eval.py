# -*- coding: utf-8 -*-
"""评测入口。

同一套题、同一个裁判，对照资料检索（`/api/search`）与智能问答（`/api/ask`），
指标写入 results 目录。

本脚本只通过 HTTP 访问后端，不 import 任何业务模块。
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

MODES = ("search", "qa")
MODE_LABELS: dict[str, str] = {"search": "资料检索", "qa": "智能问答"}
SEARCH_TOP_K = 5

_CN_PUNCT = re.compile(r"[\s，。、；：！？“”‘’（）《》,.;:!?()\[\]【】\-—·…]")


def _load_questions(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"评测集不存在：{path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    required = {
        "question_id", "question", "answer", "answer_points", "source_doc_id",
        "source_page", "question_type", "allow_refuse", "difficulty", "matter_id",
    }
    missing = required - set(rows[0].keys() if rows else [])
    if missing:
        raise ValueError(f"评测集缺少列：{', '.join(sorted(missing))}")
    for row in rows:
        points = [point.strip() for point in row.get("answer_points", "").split("|") if point.strip()]
        if row.get("allow_refuse", "").strip().lower() != "true" and not points:
            raise ValueError(f"题目 {row.get('question_id', '')} 缺少答案要点")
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
    """词项覆盖率：标准文本的词项在回答中出现的比例。"""
    standard_tokens = _tokens(standard)
    if not standard_tokens:
        return 0.0
    answer_tokens = _tokens(answer)
    return len(standard_tokens & answer_tokens) / len(standard_tokens)


def answer_point_coverage(points: str, answer: str) -> tuple[int, int, float]:
    """计算逐个答案要点的覆盖率；全部要点命中才判为达标。"""
    required = [point.strip() for point in points.split("|") if point.strip()]
    if not required:
        return 0, 0, 0.0
    covered = sum(answer_coverage(point, answer) >= ANSWER_COVERAGE_THRESHOLD for point in required)
    return covered, len(required), covered / len(required)


REFUSE_MARKER = "没查到"


def _is_refused(body: dict[str, Any]) -> bool:
    """拒答判定：接口状态为 refused，或回答含“没查到”。"""
    return body.get("result_status") == "refused" or REFUSE_MARKER in (body.get("answer") or "")


def _is_unavailable(body: dict[str, Any]) -> bool:
    """模型不可用（首句前失败或超时）的响应值得重试，并单列为降级。"""
    return body.get("result_status") == "unavailable"


def _search_view(body: dict[str, Any]) -> dict[str, Any]:
    """把检索响应转成与问答响应相同的字段：命中块视为引用，正文拼接供要点匹配。"""
    chunks = [chunk for chunk in body.get("chunks") or [] if (chunk.get("score") or 0) > 0]
    return {
        "answer": "\n".join(chunk.get("text", "") for chunk in chunks),
        "citations": chunks,
        "problems": [],
        "result_status": "answered" if chunks else "refused",
        "model_calls": 0,
        "tool_trace": [],
    }


def _ask(
    client: httpx.Client,
    api_base: str,
    question: str,
    mode: str | None = "qa",
    retries: int = 2,
    retry_wait: float = 2.0,
) -> dict[str, Any]:
    """按模式请求后端。`qa`（默认）走 `/api/ask`，`search` 走 `/api/search`。"""
    is_search = mode == "search"
    path = "/api/search" if is_search else "/api/ask"
    payload: dict[str, Any] = {"query": question}
    if is_search:
        payload["top_k"] = SEARCH_TOP_K
    else:
        payload["stream"] = False
    last: dict[str, Any] = {}
    overall_started = time.perf_counter()
    for attempt in range(retries + 1):
        started = time.perf_counter()
        retryable = False
        wait = retry_wait * (2 ** attempt)
        try:
            response = client.post(f"{api_base}{path}", json=payload)
            latency = int((time.perf_counter() - started) * 1000)
            if response.status_code != 200:
                last = {
                    "error": f"HTTP {response.status_code}",
                    "latency_ms": latency,
                    "status_code": response.status_code,
                }
                retryable = response.status_code == 429 or response.status_code >= 500
                retry_after = getattr(response, "headers", {}).get("Retry-After")
                if response.status_code == 429 and retry_after:
                    try:
                        wait = min(30.0, max(0.0, float(retry_after)))
                    except ValueError:
                        pass
            else:
                body = response.json()
                if is_search:
                    body = _search_view(body)
                body["server_latency_ms"] = body.get("latency_ms") or latency
                body["latency_ms"] = int((time.perf_counter() - overall_started) * 1000)
                if not _is_unavailable(body):
                    body["retries_attempted"] = attempt
                    return body
                last = body
                last["degraded"] = True
                retryable = True
        except (httpx.HTTPError, ValueError) as exc:
            last = {
                "error": f"{type(exc).__name__}: {exc}",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }
            retryable = True
        if attempt < retries and retryable:
            time.sleep(wait)
        else:
            break
    last["latency_ms"] = int((time.perf_counter() - overall_started) * 1000)
    last["retries_attempted"] = min(retries, attempt)
    return last


def _p95(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))] if ordered else 0


def _avg(values: list[int | float], digits: int = 0) -> float | int:
    if not values:
        return 0
    value = statistics.mean(values)
    return round(value, digits) if digits else int(value)


def _mode_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """汇总一个模式的指标。错误响应不计入质量率与延迟；检索模式不计拒答和引用校验。"""
    empty = {
        "questions": 0, "answered": 0,
        "answer_questions": 0, "refuse_questions": 0,
        "cite_hit_rate": 0.0, "answer_correct_rate": 0.0,
        "refuse_correct_rate": 0.0, "citation_pass_rate": None,
        "avg_latency_ms": 0, "p50_latency_ms": 0, "p95_latency_ms": 0,
        "request_errors": 0, "degraded_answers": 0,
        "avg_model_calls": 0.0, "avg_tool_calls": 0.0,
        "avg_first_delta_ms": 0, "p95_first_delta_ms": 0,
    }
    total = len(rows)
    if not total:
        return empty
    is_search = rows[0]["mode"] == "search"
    valid_rows = [row for row in rows if not row.get("error")]
    cite_rows = [row for row in valid_rows if row["source_doc_id"]]
    cite_hits = [
        row for row in cite_rows
        if any(citation.get("doc_id") == row["source_doc_id"] for citation in row.get("citations", []))
    ]
    answer_rows = [row for row in valid_rows if not row["is_refuse"]]
    answer_correct = [
        row for row in answer_rows
        if row["points_required"] > 0 and row["points_covered"] == row["points_required"]
    ]
    refuse_rows = [] if is_search else [row for row in valid_rows if row["is_refuse"]]
    refuse_correct = [row for row in refuse_rows if row["refused"]]
    no_problems = [row for row in valid_rows if not row.get("problems")]
    latencies = [row["latency_ms"] for row in valid_rows if row.get("latency_ms")]
    first_deltas = [row["first_delta_ms"] for row in valid_rows if row.get("first_delta_ms")]
    citation_pass_rate = None if is_search else (
        round(len(no_problems) / len(valid_rows), 4) if valid_rows else 0.0
    )
    return {
        **empty,
        "questions": total,
        "answered": sum(1 for row in valid_rows if not row["refused"]),
        "answer_questions": len(answer_rows),
        "refuse_questions": len(refuse_rows),
        "cite_hit_rate": round(len(cite_hits) / len(cite_rows), 4) if cite_rows else 0.0,
        "answer_correct_rate": round(len(answer_correct) / len(answer_rows), 4) if answer_rows else 0.0,
        "refuse_correct_rate": round(len(refuse_correct) / len(refuse_rows), 4) if refuse_rows else 0.0,
        "citation_pass_rate": citation_pass_rate,
        "avg_latency_ms": _avg(latencies),
        "p50_latency_ms": int(statistics.median(latencies)) if latencies else 0,
        "p95_latency_ms": _p95(latencies),
        "request_errors": sum(1 for row in rows if row.get("error")),
        "degraded_answers": sum(1 for row in rows if row.get("degraded") and not row.get("error")),
        "avg_model_calls": _avg([row.get("model_calls", 0) for row in valid_rows], 2),
        "avg_tool_calls": _avg([row.get("tool_calls", 0) for row in valid_rows], 2),
        "avg_first_delta_ms": _avg(first_deltas),
        "p95_first_delta_ms": _p95(first_deltas),
    }


def _write_per_question(path: Path, rows: list[dict[str, Any]]) -> None:
    columns = [
        "mode", "question_id", "question_type", "difficulty", "question",
        "answer", "standard_answer", "points_covered", "points_required", "point_coverage",
        "cite_hit", "refused", "confidence", "citation_count", "problem_count",
        "result_status", "model_calls", "tool_calls", "first_delta_ms",
        "latency_ms", "retries_attempted", "degraded", "error",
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
                "points_covered": row["points_covered"],
                "points_required": row["points_required"],
                "point_coverage": f"{row['point_coverage']:.2f}",
                "cite_hit": "1" if row["cite_hit"] else "0",
                "refused": "1" if row["refused"] else "0",
                "confidence": row.get("confidence", ""),
                "citation_count": len(row.get("citations", [])),
                "problem_count": len(row.get("problems", [])),
                "result_status": row.get("result_status", ""),
                "model_calls": row.get("model_calls", 0),
                "tool_calls": row.get("tool_calls", 0),
                "first_delta_ms": row.get("first_delta_ms", 0),
                "latency_ms": row.get("latency_ms", 0),
                "retries_attempted": row.get("retries_attempted", 0),
                "degraded": "1" if row.get("degraded") else "0",
                "error": row.get("error", ""),
            })


def _table(metrics: list[dict[str, Any]]) -> str:
    """生成统一格式的指标表；列顺序与 `eval/report.md` 保持一致。"""
    lines = [
        "| 模式 | 题数 | 出处命中率 | 要点达标率 | 拒答正确率 | 引用校验通过率 | 平均延迟 | p95延迟 "
        "| 平均模型调用 | 平均工具调用 | 平均首句耗时 | 请求错误 | 模型不可用 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in metrics:
        answer_rate = f"{item['answer_correct_rate']:.2%}" if item.get("answer_questions") else "—"
        refuse_rate = f"{item['refuse_correct_rate']:.2%}" if item.get("refuse_questions") else "—"
        citation_rate = f"{item['citation_pass_rate']:.2%}" if item.get("citation_pass_rate") is not None else "—"
        p95 = item.get("p95_latency_ms")
        p95_text = f"{p95} ms" if p95 else "—"
        first = item.get("avg_first_delta_ms")
        first_text = f"{first} ms" if first else "—"
        is_qa = item["mode"] == "qa"
        calls = f"{item.get('avg_model_calls', 0):.2f}" if is_qa else "—"
        tools = f"{item.get('avg_tool_calls', 0):.2f}" if is_qa else "—"
        lines.append(
            f"| {item['label']} | {item['questions']} | {item['cite_hit_rate']:.2%} | "
            f"{answer_rate} | {refuse_rate} | "
            f"{citation_rate} | {item['avg_latency_ms']} ms | {p95_text} | "
            f"{calls} | {tools} | {first_text} | "
            f"{item['request_errors']} | {item['degraded_answers']} |"
        )
    return "\n".join(lines)


def _failure_lines(rows: list[dict[str, Any]], limit: int = 10) -> str:
    failures = [
        row for row in rows
        if row["mode"] == "qa" and (
            row.get("error")
            or (row["is_refuse"] and not row["refused"])
            or (not row["is_refuse"] and row["refused"])
            or (not row["is_refuse"] and row["points_covered"] < row["points_required"])
        )
    ]
    if not failures:
        return "智能问答组没有失败案例。"
    lines = ["| 题目 | 类型 | 要点覆盖 | 失败原因 |", "|---|---|---:|---|"]
    for row in failures[:limit]:
        if row.get("error"):
            reason = f"请求失败：{row['error']}"
        elif row["is_refuse"] and not row["refused"]:
            reason = "应拒答但给出了回答"
        elif row["refused"]:
            reason = "有依据题被拒答"
        else:
            reason = "答案要点未全部覆盖"
        lines.append(
            f"| {row['question']} | {row['question_type']} | "
            f"{row['points_covered']}/{row['points_required']} | {reason} |"
        )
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


def _notes_section() -> str:
    """报告末尾的口径说明与限制，随脚本一起生成，避免手工追加。"""
    return "\n".join([
        "## 五、口径与限制",
        "",
        "- 本报告全部内容由脚本生成；如需补充人工分析，请另建文件，不要直接改写本报告。",
        "- 指标为规则判定：答案要点按题库人工标注的原子要点逐项计算，词项覆盖率 ≥ 0.6 记为命中；"
        "资料检索组以命中块正文代替回答，不计算拒答正确率、引用校验通过率及模型指标。",
        "- 模型不可用以 `result_status=unavailable` 判定，已按重试次数重试；排查时应结合 `logs/app-*.log`。",
        "- 工具调用数取 `tool_trace` 长度，首句耗时取 `timings_ms.first_delta_ms`（非流式请求可能缺失，此时不计入均值）。",
        "- 限定题量、连接失败或大规模降级时，本报告只能作为诊断材料，不能当作正式性能基线。",
        "",
    ])


def _write_report(
    path: Path,
    metrics: dict[str, list[dict[str, Any]]],
    rows: list[dict[str, Any]],
    meta: dict[str, Any],
) -> None:
    items = metrics["compare_rag"]
    search = next((item for item in items if item["mode"] == "search"), None)
    qa = next((item for item in items if item["mode"] == "qa"), None)
    conclusion: list[str] = []
    if search and qa:
        diff = (qa["answer_correct_rate"] - search["answer_correct_rate"]) * 100
        conclusion.append(
            f"智能问答答案要点达标率为 {_pct(qa['answer_correct_rate'])}%，"
            f"资料检索命中块为 {_pct(search['answer_correct_rate'])}%，"
            f"{'高出' if diff >= 0 else '低了'} {abs(diff):.1f} 个百分点。"
        )
        conclusion.append(
            f"出处命中率：智能问答 {_pct(qa['cite_hit_rate'])}%，资料检索 {_pct(search['cite_hit_rate'])}%。"
        )
    if qa:
        conclusion.append(
            f"智能问答平均模型调用 {qa['avg_model_calls']:.2f} 次、工具调用 {qa['avg_tool_calls']:.2f} 次，"
            f"平均延迟 {qa['avg_latency_ms']} ms。"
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
            "- 对照组：资料检索（`POST /api/search`，取正分命中块）与智能问答（`POST /api/ask`）。",
            "- 判定方式：按题库中人工标注的原子答案要点逐点计算，单点词项覆盖率 ≥ 0.6 视为命中；所有要点命中才计为答案达标。"
            "拒答按 `result_status=refused` 或回答含“没查到”判定，并对照 `allow_refuse`。"
            "引用校验通过率是回答无未核验句（problems 为空）的题目占比。",
            f"- 请求失败 {meta['failed_requests']} 次；成功响应中模型不可用 {meta['degraded_answers']} 次。错误响应不计入质量率与延迟。",
            "- 重复运行可能因大模型采样产生小幅波动。",
            "",
            "## 二、指标对照",
            "",
            _table(items),
            "",
            "## 三、失败案例",
            "",
            _failure_lines(rows),
            "",
            "## 四、结论",
            "",
            "\n".join(f"- {line}" for line in conclusion),
            "",
            _notes_section(),
        ]),
        encoding="utf-8",
    )


def run_eval(
    api_base: str,
    questions_path: Path,
    out_dir: Path | None = None,
    mode: str = "all",
    limit: int | None = None,
    timeout: float = 120.0,
    retries: int = 2,
    sleep_between: float = 0.3,
) -> dict[str, Any]:
    """跑评测并写出逐题明细、汇总、元信息与报告。

    Args:
        api_base: 后端基地址。
        questions_path: 评测集 CSV 路径。
        out_dir: 结果输出目录；省略时按本次开始时间生成 `eval/results/YYYYMMDD_HHMMSS/`。
        mode: all（检索与问答）、search（仅资料检索）或 qa（仅智能问答）。
        limit: 只跑前 N 题，用于冒烟。
        timeout: 单次请求超时秒数。
        retries: 模型不可用或限流时的重试次数。
        sleep_between: 两次请求之间的间隔秒数，降低模型服务限流概率。

    Returns:
        写出的汇总字典。
    """
    if mode != "all" and mode not in MODES:
        raise ValueError(f"未知的评测模式：{mode}")
    questions = _load_questions(questions_path)
    if limit:
        questions = questions[:limit]
    modes = list(MODES) if mode == "all" else [mode]

    started_at = datetime.now()
    if out_dir is None:
        out_dir = ROOT / "eval" / "results" / started_at.strftime("%Y%m%d_%H%M%S")
    rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=timeout) as client:
        for current in modes:
            for question in questions:
                body = _ask(client, api_base, question["question"], current, retries=retries, retry_wait=2.0)
                if sleep_between:
                    time.sleep(sleep_between)
                answer = body.get("answer") or ""
                is_refuse = question.get("allow_refuse", "false").strip().lower() == "true"
                points_covered, points_required, point_coverage = answer_point_coverage(
                    question.get("answer_points", ""), answer
                )
                citations = body.get("citations") or []
                rows.append({
                    "mode": current,
                    "question_id": question["question_id"],
                    "question_type": question["question_type"],
                    "difficulty": question.get("difficulty", ""),
                    "question": question["question"],
                    "standard_answer": question["answer"],
                    "source_doc_id": question["source_doc_id"],
                    "answer": answer,
                    "points_covered": points_covered,
                    "points_required": points_required,
                    "point_coverage": round(point_coverage, 4),
                    "cite_hit": any(c.get("doc_id") == question["source_doc_id"] for c in citations)
                    if question["source_doc_id"] else False,
                    "is_refuse": is_refuse,
                    "refused": _is_refused(body),
                    "confidence": (body.get("confidence") or {}).get("level", ""),
                    "citations": citations,
                    "problems": body.get("problems") or [],
                    "result_status": body.get("result_status", ""),
                    "model_calls": body.get("model_calls", 0),
                    "tool_calls": len(body.get("tool_trace") or []),
                    "first_delta_ms": (body.get("timings_ms") or {}).get("first_delta_ms", 0),
                    "latency_ms": body.get("latency_ms", 0),
                    "retries_attempted": body.get("retries_attempted", 0),
                    "error": body.get("error", ""),
                    "degraded": bool(body.get("degraded")) and not bool(body.get("error")),
                })

    # 汇总键沿用 `/api/eval/summary` 的 compare_rag 分组：两种模式依次放入其中。
    metrics: dict[str, list[dict[str, Any]]] = {
        "compare_rag": [
            {
                "mode": item,
                "label": MODE_LABELS[item],
                **_mode_metrics([row for row in rows if row["mode"] == item]),
            }
            for item in modes
        ],
        "compare_recall": [],
        "ablation": [],
    }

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
        "modes": modes,
        "question_count": question_count,
        "type_counts": type_counts,
        "docs": stats.get("docs"),
        "chunks": stats.get("chunks"),
        "model": stats.get("model"),
        "python": sys.version.split()[0],
        "degraded_answers": sum(1 for row in rows if row.get("degraded") and not row.get("error")),
        "failed_requests": sum(1 for row in rows if row.get("error")),
        "retries_attempted": sum(int(row.get("retries_attempted", 0)) for row in rows),
        "retries": retries,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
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
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # 每次结果写入自己的时间目录，并在 eval/report.md 保留最新一份副本。
    report_path = out_dir / "report.md"
    _write_report(report_path, metrics, rows, meta)
    REPORT_PATH.write_text(report_path.read_text(encoding="utf-8"), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="校园百事通：评测脚本")
    parser.add_argument("--api-base", default="http://127.0.0.1:8000")
    default_questions = config.eval_path()
    if not default_questions.is_absolute():
        default_questions = ROOT / default_questions
    parser.add_argument("--questions", type=Path, default=default_questions)
    parser.add_argument(
        "--out", type=Path, default=None,
        help="结果目录；省略时写入 eval/results/<本次开始时间>/",
    )
    parser.add_argument("--mode", choices=("all", *MODES), default="all",
                        help="all 同时跑资料检索与智能问答；search 或 qa 只跑一种")
    parser.add_argument("--limit", type=int, default=None, help="只跑前 N 题")
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--retries", type=int, default=2, help="模型不可用或限流时的重试次数")
    parser.add_argument("--sleep", type=float, default=0.3, help="请求间隔秒数")
    args = parser.parse_args(argv)

    try:
        summary = run_eval(
            api_base=args.api_base.rstrip("/"),
            questions_path=args.questions,
            out_dir=args.out,
            mode=args.mode,
            limit=args.limit,
            timeout=args.timeout,
            retries=args.retries,
            sleep_between=args.sleep,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(exc)
        return 2

    for item in summary.get("compare_rag", []):
        print(
            f"{item['label']:<8} 题数 {item['questions']:>3} "
            f"出处命中 {item['cite_hit_rate']:.2%} "
            f"答案正确 {item['answer_correct_rate']:.2%} "
            f"拒答正确 {item['refuse_correct_rate']:.2%} "
            f"平均延迟 {item['avg_latency_ms']} ms "
            f"模型调用 {item['avg_model_calls']:.2f} 工具调用 {item['avg_tool_calls']:.2f} "
            f"首句 {item['avg_first_delta_ms']} ms"
        )
    degraded = summary.get("run_meta", {}).get("degraded_answers", 0)
    errors = summary.get("run_meta", {}).get("failed_requests", 0)
    if degraded:
        print(f"[WARNING] {degraded} successful responses reported the model as unavailable.")
    if errors:
        print(f"[WARNING] {errors} requests failed after retries.")
    print(f"Results written to {args.out or 'eval/results/<timestamp>'}, report at {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
