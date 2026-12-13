"""校园速查和校园生活的独立存储，不参与知识库检索。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Iterator
from uuid import uuid4

import config


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    path = config.campus_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS campus (section TEXT PRIMARY KEY, "
                   "revision TEXT NOT NULL, categories TEXT NOT NULL)")
        yield db


def load_section(section: str) -> dict:
    with _database() as db:
        query = "SELECT revision, categories FROM campus WHERE section = ?"
        row = db.execute(query, (section,)).fetchone()
        if row is None:
            # 仅首次使用时填入示例；多个请求同时初始化也不能覆盖已经保存的内容。
            samples = json.loads(Path(__file__).with_name("campus_samples.json").read_text(encoding="utf-8"))
            db.execute("INSERT OR IGNORE INTO campus VALUES (?, ?, ?)",
                       (section, uuid4().hex, json.dumps(samples[section], ensure_ascii=False)))
            row = db.execute(query, (section,)).fetchone()
        return {"revision": row[0], "categories": json.loads(row[1])}


def save_section(section: str, revision: str, categories: list[dict]) -> str | None:
    """在同一条更新语句里校验版本并替换整栏；冲突时不写入。"""
    new_revision = uuid4().hex
    with _database() as db:
        result = db.execute(
            "UPDATE campus SET revision = ?, categories = ? WHERE section = ? AND revision = ?",
            (new_revision, json.dumps(categories, ensure_ascii=False), section, revision),
        )
        return new_revision if result.rowcount else None
