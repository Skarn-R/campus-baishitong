# -*- coding: utf-8 -*-
"""反馈存储：每个 msg_id 只保留最新一条，JSONL 持久化。"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
FEEDBACK_PATH = DATA_DIR / "feedback.jsonl"
_LOCK = threading.RLock()


def save_feedback(msg_id: str, rating: str, comment: str | None = None) -> dict[str, Any]:
    """插入或覆盖某个消息的反馈，原子替换 JSONL 文件。"""
    item = {
        "msg_id": msg_id.strip(),
        "rating": rating,
        "comment": (comment or "").strip() or None,
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    with _LOCK:
        records: dict[str, dict[str, Any]] = {}
        if FEEDBACK_PATH.exists():
            for line in FEEDBACK_PATH.read_text(encoding="utf-8").splitlines():
                try:
                    old = json.loads(line)
                    if old.get("msg_id"):
                        records[old["msg_id"]] = old
                except (ValueError, TypeError):
                    continue
        records[item["msg_id"]] = item
        FEEDBACK_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = FEEDBACK_PATH.with_suffix(".jsonl.tmp")
        temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records.values()), encoding="utf-8")
        os.replace(temporary, FEEDBACK_PATH)
    return item
