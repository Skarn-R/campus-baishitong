"""同题对照。仅通过 HTTP 访问系统，单独保存原始响应、逐题评分和汇总。"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

import config
from eval.scoring_v2 import score_question

QUESTIONS = Path(__file__).with_name("comparison_questions.json")
MODES = {"search": "资料检索", "qa": "智能问答"}


def history_for(case: dict) -> list[dict]:
    """追问题的前一轮主题转成一轮历史，历史只用于理解指代，事实仍由本轮检索取得。"""
    topic = case.get("context")
    if not topic:
        return []
    return [{"role": "user", "content": topic}, {"role": "assistant", "content": "好的，请继续提问。"}]


def request(client: httpx.Client, case: dict, mode: str) -> dict:
    payload: dict = {"query": case["question"]}
    if mode == "qa":
        payload.update(stream=True)
        history = history_for(case)
        if history:
            payload["history"] = history
    start = time.monotonic()
    record = {"id": case["id"], "mode": mode, "first_ms": None, "first_progress_ms": None}
    try:
        if mode == "search":
            response = client.post("/api/search", json=payload)
            response.raise_for_status()
            record["body"] = response.json()
        else:
            with client.stream("POST", "/api/ask", json=payload) as response:
                response.raise_for_status()
                event = ""
                for line in response.iter_lines():
                    if line.startswith("event: "):
                        event = line[7:]
                    elif line.startswith("data: "):
                        if event == "progress" and record["first_progress_ms"] is None:
                            record["first_progress_ms"] = round((time.monotonic() - start) * 1000)
                        if event == "delta" and record["first_ms"] is None:
                            record["first_ms"] = round((time.monotonic() - start) * 1000)
                        if event == "final":
                            record["body"] = json.loads(line[6:])
                if "body" not in record:
                    record["error"] = "缺少最终响应"
    except (httpx.HTTPError, ValueError) as exc:
        record["error"] = str(exc)
    record["latency_ms"] = round((time.monotonic() - start) * 1000)
    return record


def score(case: dict, record: dict) -> dict:
    mode = record["mode"]
    body = record.get("body", {})
    status = body.get("result_status")
    error = record.get("error") or (status if status in ("unavailable", "interrupted") else "")
    expected = {title for part in case["parts"] for title in part.get("titles", [])}
    blocks = body.get("citations", []) + [c for c in body.get("chunks", []) if c["score"] > 0]
    found = {c["doc_title"] for c in blocks}
    row = {
        "id": case["id"], "category": case["category"], "question": case["question"], "mode": mode,
        "answer": body.get("answer", ""), "error": error, "latency_ms": record["latency_ms"],
        "first_ms": record["first_ms"], "model_calls": body.get("model_calls", 0),
        "model_attempts": body.get("model_attempts"), "tool_calls": len(body.get("tool_trace") or []),
        "status": status or "", "sources": "、".join(sorted(found)),
        "first_progress_ms": record.get("first_progress_ms"),
        **{name: body.get("timings_ms", {}).get(name) for name in ("retrieval_ms", "first_delta_ms", "total_ms")},
        "coverage": len(expected & found) / len(expected) if expected and not error else None,
        "complete": None, "supported": None, "topics": None,
        "parts": 0, "parts_passed": 0, "sources_expected": 0, "sources_matched": 0,
        "refusals": 0, "refusals_passed": 0,
    }
    if mode == "search" or error:
        return row
    result = score_question(case, body)
    for spec, part in zip(case["parts"], result["parts"]):
        if spec.get("clarify"):
            part["complete"] = status == "clarify" or bool(body.get("clarification")) or (
                "？" in part["text"] and "哪" in part["text"])
        row["parts"] += 1
        row["parts_passed"] += int(part["complete"])
        if part["expected_titles"]:
            row["sources_expected"] += 1
            row["sources_matched"] += int(part["titles"] == part["expected_titles"])
        if part["expect_refuse"]:
            row["refusals"] += 1
            row["refusals_passed"] += int(part["complete"])
    row["complete"] = all(part["complete"] for part in result["parts"])
    row["supported"] = row["complete"] and result["sources_complete"] and not body.get("problems")
    if len(case["parts"]) > 1:
        row["topics"] = all(part["text"].strip() for part in result["parts"])
    return row


def summarize(rows: list[dict]) -> dict:
    valid = [r for r in rows if not r["error"]]
    times = sorted(r["latency_ms"] for r in valid)
    metrics = {"count": len(rows), "errors": len(rows) - len(valid),
               "passed": sum(r["complete"] is True for r in valid),
               "calls": sum(r["model_calls"] for r in rows),
               "tools": sum(r["tool_calls"] for r in rows),
               "refused": sum(r["status"] == "refused" for r in rows),
               "p95_ms": times[math.ceil(len(times) * .95) - 1] if times else None}
    attempts = [r["model_attempts"] for r in rows if r["model_attempts"] is not None]
    metrics["attempts"] = sum(attempts) if attempts else None
    for name in ("coverage", "complete", "supported", "topics", "latency_ms", "first_ms",
                 "first_progress_ms", "retrieval_ms", "first_delta_ms", "total_ms"):
        values = [r[name] for r in valid if r[name] is not None]
        metrics[name] = round(statistics.mean(values), 4) if values else None
    for name, passed, total in (("part_completion", "parts_passed", "parts"),
                                ("source_match", "sources_matched", "sources_expected"),
                                ("refusal_accuracy", "refusals_passed", "refusals")):
        count = sum(r[total] for r in valid)
        correct = sum(r[passed] for r in valid)
        metrics[name] = {"passed": correct, "total": count, "rate": round(correct / count, 4) if count else None}
    return metrics


def report(path: Path, cases: list[dict]) -> None:
    by_id = {case["id"]: case for case in cases}
    records = [json.loads(line) for line in (path / "responses.jsonl").read_text("utf-8").splitlines()]
    rows = [score(by_id[record["id"]], record) for record in records]
    with (path / "per_question.csv").open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {}
    lines = ["# 校园示例题同题对照", "", "每组使用相同题目。追问题给智能问答带上一轮历史。", "",
             "| 组别 | 题数 | 异常 | 拒答 | 达标 / 全部 | 目标文档覆盖 | 有效响应达标率 | 达标且出处匹配 | 平均毫秒 | P95 毫秒 | 模型调用 | 工具调用 | 上游请求 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for mode, label in MODES.items():
        group = [r for r in rows if r["mode"] == mode]
        stats = summarize(group)
        summary[mode] = {**stats, "categories": {
            kind: summarize([r for r in group if r["category"] == kind])
            for kind in sorted({r["category"] for r in group})
        }}
        rates = ["—" if stats[k] is None else f"{stats[k]:.1%}" for k in ("coverage", "complete", "supported")]
        passed = "—" if mode == "search" else f"{stats['passed']}/{len(group)}"
        attempts = stats["attempts"] if stats["attempts"] is not None else "—"
        lines.append(f"| {label} | {len(group)} | {stats['errors']} | {stats['refused']} | {passed} | "
                     + " | ".join(rates) + f" | {stats['latency_ms']} | {stats['p95_ms']} | {stats['calls']} | {stats['tools']} | {attempts} |")
    lines.extend(["", "覆盖率按有标准来源的题计算。检索取正分候选文档，问答取实际引用。拒答列统计 result_status 为 refused 的题数。整题要求所有分项要点、拒答或澄清均达标。",
                  "异常含网络错误、模型不可用和中断，单列并排除出质量和耗时均值。模型调用按逻辑调用计。规则匹配可能漏计同义表达，请结合逐题明细复核。"])
    (path / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
    (path / "report.md").write_text("\n".join(lines) + "\n", "utf-8")


def run(base: str, limit: int | None, workers: int, ids: list[str] | None = None) -> Path:
    cases = json.loads(QUESTIONS.read_text("utf-8"))[:limit]
    if ids:
        missing = set(ids) - {case["id"] for case in cases}
        if missing:
            raise ValueError(f"题库中找不到以下题号：{sorted(missing)}")
        cases = [case for case in cases if case["id"] in ids]
    start = datetime.now()
    path = config.eval_results_dir() / "comparison" / start.strftime("%Y%m%d_%H%M%S_%f")
    with httpx.Client(base_url=base, timeout=120, trust_env=config.use_system_proxy(base)) as client:
        stats = client.get("/api/stats")
        stats.raise_for_status()
        path.mkdir(parents=True)
        meta = {"started": start.isoformat(), "stats": stats.json(), "workers": workers,
                "questions": len(cases), "ids": [case["id"] for case in cases],
                "sha256": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest()}
        (path / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
        print(path, flush=True)
        with (path / "responses.jsonl").open("w", encoding="utf-8") as output, ThreadPoolExecutor(workers) as pool:
            futures = []
            next_ask = 0.0
            for case in cases:
                for mode in MODES:
                    # 按后端每分钟 20 次问答的额度发起请求，检索不消耗该额度。
                    if mode != "search":
                        time.sleep(max(0.0, next_ask - time.monotonic()))
                        next_ask = time.monotonic() + 3.05
                    futures.append(pool.submit(request, client, case, mode))
                while futures and futures[0].done():
                    output.write(json.dumps(futures.pop(0).result(), ensure_ascii=False) + "\n")
                output.flush()
            for future in futures:
                output.write(json.dumps(future.result(), ensure_ascii=False) + "\n")
    report(path, cases)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default=config.api_base_url())
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--limit", type=int)
    subset.add_argument("--ids", nargs="+", help="只评测指定题号，例如 c21 c46")
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("题数必须为正数")
    run(args.api_base, args.limit, args.workers, args.ids)
