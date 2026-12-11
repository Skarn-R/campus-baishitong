# -*- coding: utf-8 -*-
"""评测汇总接口：读取 `eval/results/summary.json` 供管理后台看板展示。"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter

import config
from agent.api.common import ROOT, log_event
from agent.api.models import EvalModeMetric, EvalSummaryResponse

router = APIRouter(tags=["评测"])


@router.get(
    "/api/eval/summary",
    response_model=EvalSummaryResponse,
    summary="评测汇总",
)
def eval_summary() -> EvalSummaryResponse:
    """读取 `eval/results/summary.json`；不存在时返回 available=False。"""
    path = config.eval_summary_path()
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        return EvalSummaryResponse(available=False)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log_event(logging.WARNING, "eval_summary_unreadable", path=str(path))
        return EvalSummaryResponse(available=False)
    return EvalSummaryResponse(
        available=True,
        generated_at=data.get("generated_at"),
        total_questions=int(data.get("total_questions", 0)),
        run_meta=data.get("run_meta", {}),
        compare_rag=[EvalModeMetric(**item) for item in data.get("compare_rag", [])],
        compare_recall=[EvalModeMetric(**item) for item in data.get("compare_recall", [])],
        ablation=[EvalModeMetric(**item) for item in data.get("ablation", [])],
    )
