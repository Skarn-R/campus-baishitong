"""知识库任务的持久化队列。"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from kb.database import KnowledgeDatabase


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class KnowledgeTask:
    id: str
    kind: str
    version_id: str | None
    payload: dict[str, Any]


class TaskCancelled(Exception):
    """任务在可安全中断的阶段收到取消请求。"""


def enqueue(db: sqlite3.Connection, kind: str, version_id: str | None, payload: dict[str, Any]) -> str:
    task_id = f"t_{uuid4().hex}"
    db.execute(
        """INSERT INTO ingestion_tasks (id, kind, version_id, payload, status, stage, created_at)
           VALUES (?, ?, ?, ?, 'queued', '等待处理', ?)""",
        (task_id, kind, version_id, json.dumps(payload, ensure_ascii=False), utc_now()),
    )
    return task_id


class TaskQueue:
    def __init__(self, database: KnowledgeDatabase) -> None:
        self.database = database

    def recover(self) -> None:
        """启动时重新排队未提交结果的任务，取消请求继续有效。"""
        with self.database.connection(write=True) as db:
            db.execute(
                """UPDATE ingestion_tasks SET status = 'cancelled', stage = '已取消', finished_at = ?
                   WHERE status = 'running' AND cancel_requested = 1""", (utc_now(),),
            )
            db.execute(
                """UPDATE ingestion_tasks SET status = 'queued', stage = '重启后等待恢复', done = 0, total = 0
                   WHERE status = 'running'"""
            )

    def claim(self, task_id: str | None = None) -> KnowledgeTask | None:
        with self.database.connection(write=True) as db:
            row = db.execute(
                """SELECT * FROM ingestion_tasks WHERE status = 'queued' AND (? IS NULL OR id = ?)
                   ORDER BY created_at, rowid LIMIT 1""", (task_id, task_id),
            ).fetchone()
            if row is None:
                return None
            db.execute(
                """UPDATE ingestion_tasks SET status = 'running', attempts = attempts + 1, started_at = ?
                   WHERE id = ?""", (utc_now(), row["id"]),
            )
            return KnowledgeTask(row["id"], row["kind"], row["version_id"], json.loads(row["payload"]))

    def stage(self, task_id: str, stage: str, done: int = 0, total: int = 0) -> None:
        with self.database.connection(write=True) as db:
            self.check_cancel(db, task_id)
            db.execute("UPDATE ingestion_tasks SET stage = ?, done = ?, total = ? WHERE id = ?",
                       (stage, done, total, task_id))

    @staticmethod
    def check_cancel(db: sqlite3.Connection, task_id: str) -> None:
        row = db.execute("SELECT cancel_requested FROM ingestion_tasks WHERE id = ?", (task_id,)).fetchone()
        if row is not None and row["cancel_requested"]:
            raise TaskCancelled()

    @classmethod
    def complete(cls, db: sqlite3.Connection, task_id: str, message: str) -> None:
        """由处理器在提交业务结果的同一事务中完成任务。"""
        cls.check_cancel(db, task_id)
        db.execute(
            """UPDATE ingestion_tasks SET status = 'completed', stage = '已完成', message = ?,
               done = total, finished_at = ? WHERE id = ? AND status = 'running'""",
            (message, utc_now(), task_id),
        )

    def finish_error(self, task_id: str, code: str, message: str, *, cancelled: bool = False) -> None:
        with self.database.connection(write=True) as db:
            db.execute(
                """UPDATE ingestion_tasks SET status = ?, stage = ?, error_code = ?, message = ?, finished_at = ?
                   WHERE id = ? AND status = 'running'""",
                ("cancelled" if cancelled else "failed", "已取消" if cancelled else "失败",
                 code, message, utc_now(), task_id),
            )

    def cancel(self, task_id: str) -> None:
        with self.database.connection(write=True) as db:
            status = self._task_status(db, task_id)
            irreversible = db.execute(
                """SELECT 1 FROM ingestion_tasks t JOIN document_versions v ON v.id = t.version_id
                   WHERE t.id = ? AND t.kind = 'purge' AND v.status = 'purging'""", (task_id,),
            ).fetchone()
            if irreversible:
                raise ValueError("彻底删除已开始清理，只能等待完成或在失败后重试")
            if status == "queued":
                db.execute(
                    """UPDATE ingestion_tasks SET status = 'cancelled', stage = '已取消', cancel_requested = 1,
                       finished_at = ? WHERE id = ?""", (utc_now(), task_id),
                )
            elif status == "running":
                db.execute("UPDATE ingestion_tasks SET cancel_requested = 1 WHERE id = ?", (task_id,))
            elif status != "cancelled":
                raise ValueError("仅可取消排队或运行中的任务")

    def retry(self, task_id: str) -> None:
        with self.database.connection(write=True) as db:
            if self._task_status(db, task_id) not in {"failed", "cancelled"}:
                raise ValueError("仅可重试失败或取消的任务")
            db.execute(
                """UPDATE ingestion_tasks SET status = 'queued', stage = '等待重试', cancel_requested = 0,
                   started_at = NULL, finished_at = NULL, error_code = NULL, message = NULL, done = 0, total = 0
                   WHERE id = ?""", (task_id,),
            )

    @staticmethod
    def _task_status(db: sqlite3.Connection, task_id: str) -> str:
        row = db.execute("SELECT status FROM ingestion_tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return str(row["status"])

    def list(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self.database.connection() as db:
            return [dict(row) for row in db.execute(
                """SELECT t.*, v.original_name AS file, v.title FROM ingestion_tasks t
                   LEFT JOIN document_versions v ON v.id = t.version_id ORDER BY t.created_at DESC, t.rowid DESC
                   LIMIT ? OFFSET ?""", (limit, offset),
            )]

    def get(self, task_id: str) -> dict[str, Any]:
        with self.database.connection() as db:
            row = db.execute(
                """SELECT t.*, v.original_name AS file, v.title FROM ingestion_tasks t
                   LEFT JOIN document_versions v ON v.id = t.version_id WHERE t.id = ?""", (task_id,),
            ).fetchone()
            if row is None:
                raise KeyError(task_id)
            return dict(row)
