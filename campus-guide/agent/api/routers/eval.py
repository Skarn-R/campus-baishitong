# -*- coding: utf-8 -*-
"""评测汇总接口：按批次读取 `eval/results/<YYYYMMDD_HHMMSS>/summary.json`。"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException

import config
from agent.api.common import ROOT, log_event
from agent.api.models import EvalModeMetric, EvalSummaryResponse

router = APIRouter(tags=["评测"])

RUN_PATTERN = re.compile(r"^\d{8}_\d{6}$")
"""批次目录名：run_eval 写入时使用本次开始时间。"""


def _results_dir() -> Path:
    path = config.eval_results_dir()
    return path if path.is_absolute() else ROOT / path


def available_runs() -> list[str]:
    """列出含 summary.json 的时间批次，按名称倒序（即时间倒序）。"""
    base = _results_dir()
    if not base.is_dir():
        return []
    runs = [
        item.name
        for item in base.iterdir()
        if item.is_dir() and RUN_PATTERN.match(item.name) and (item / "summary.json").is_file()
    ]
    return sorted(runs, reverse=True)


def _resolve(run: str | None) -> tuple[Path | None, str | None]:
    """返回 (summary 路径, 批次名)；未指定批次时取最新，兼容旧的扁平结果。"""
    runs = available_runs()
    if run:
        if run not in runs:
            raise HTTPException(status_code=404, detail=f"评测批次不存在：{run}")
        return _results_dir() / run / "summary.json", run
    if runs:
        return _results_dir() / runs[0] / "summary.json", runs[0]
    legacy = config.eval_summary_path()
    if not legacy.is_absolute():
        legacy = ROOT / legacy
    return (legacy, None) if legacy.is_file() else (None, None)


@router.get(
    "/api/eval/summary",
    response_model=EvalSummaryResponse,
    summary="评测汇总",
    responses={404: {"description": "指定的评测批次不存在"}},
)
def eval_summary(run: str | None = None) -> EvalSummaryResponse:
    """读取指定批次的汇总；不传 `run` 时返回最新一批，均缺失时 available=False。"""
    runs = available_runs()
    path, run_id = _resolve(run)
    if path is None:
        return EvalSummaryResponse(available=False, available_runs=runs)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log_event(logging.WARNING, "eval_summary_unreadable", path=str(path))
        return EvalSummaryResponse(available=False, run_id=run_id, available_runs=runs)
    return EvalSummaryResponse(
        available=True,
        run_id=run_id,
        available_runs=runs,
        generated_at=data.get("generated_at"),
        total_questions=int(data.get("total_questions", 0)),
        run_meta=data.get("run_meta", {}),
        compare_rag=[EvalModeMetric(**item) for item in data.get("compare_rag", [])],
        compare_recall=[EvalModeMetric(**item) for item in data.get("compare_recall", [])],
        ablation=[EvalModeMetric(**item) for item in data.get("ablation", [])],
    )
