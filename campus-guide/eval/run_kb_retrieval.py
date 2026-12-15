"""通过公开检索接口评测本地知识库的文档召回率和延迟。"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from time import perf_counter
from typing import Any

import httpx

import config

QUESTIONS = Path(__file__).with_name("comparison_questions.json")


def measure(client: httpx.Client, cases: list[dict[str, Any]]) -> dict[str, Any]:
    samples = []
    for case in cases:
        expected = {title for part in case["parts"] for title in part.get("titles", [])}
        if not expected:
            continue
        started = perf_counter()
        response = client.post("/api/search", json={"query": case["question"], "top_k": 10})
        response.raise_for_status()
        elapsed = (perf_counter() - started) * 1000
        ranked = [hit["doc_title"] for hit in response.json()["chunks"] if hit["score"] > 0]
        first = next((i for i, title in enumerate(ranked, 1) if title in expected), None)
        samples.append((len(expected.intersection(ranked[:5])) / len(expected),
                        len(expected.intersection(ranked)) / len(expected), 1 / first if first else 0, elapsed))
    if not samples:
        raise ValueError("没有带文档标注的题目")
    count = len(samples)
    five, ten, ranks, elapsed = zip(*samples)
    return {"questions": count, "recall_at_5": round(sum(five) / count, 4),
            "recall_at_10": round(sum(ten) / count, 4), "mrr_at_10": round(sum(ranks) / count, 4),
            "p95_ms": round(sorted(elapsed)[math.ceil(.95 * count) - 1], 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default=config.api_base_url())
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    args = parser.parse_args()
    cases = json.loads(args.questions.read_text(encoding="utf-8"))
    with httpx.Client(base_url=args.api_base, timeout=15, trust_env=config.use_system_proxy(args.api_base)) as client:
        print(json.dumps(measure(client, cases), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
