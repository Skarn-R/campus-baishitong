"""向量索引的构建、校验和发布。"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from chromadb.errors import NotFoundError

import config
from kb.database import KnowledgeDatabase
from kb.repositories import indexable_chunks
from kb.tasks import KnowledgeTask, TaskQueue, utc_now
from retrieval.embed import create_embedder
from retrieval.store import create_chroma_client

def get_setting(db: sqlite3.Connection, name: str) -> str | None:
    row = db.execute("SELECT value FROM knowledge_settings WHERE name = ?", (name,)).fetchone()
    return str(row["value"]) if row else None


def set_setting(db: sqlite3.Connection, name: str, value: str) -> None:
    db.execute(
        """INSERT INTO knowledge_settings VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET value = excluded.value""",
        (name, value),
    )


def touch_corpus(db: sqlite3.Connection) -> None:
    set_setting(db, "corpus_revision", uuid4().hex)


def search_text(row: dict[str, Any]) -> str:
    return "\n".join(str(row[key]) for key in ("doc_title", "section_path", "article_number", "text") if row.get(key))


@dataclass(frozen=True)
class IndexBuild:
    name: str
    count: int
    dimension: int | None


class IndexManager:
    def __init__(self, database: KnowledgeDatabase, vector_dir: Path, lock: Any) -> None:
        self.database = database
        self.vector_dir = vector_dir
        self.lock = lock
        self.provider = config.embedding_provider()
        self.model = config.embedding_model() if self.provider == "bge" else "hash-512-v1"
        self.fingerprint = json.dumps([self.provider, self.model, "search-text-v2"])
        self.embedder = create_embedder(self.provider, self.model)
        self._client: Any = None
        self._client_lock = RLock()

    def client(self) -> Any:
        with self._client_lock:
            if self._client is None:
                self._client = create_chroma_client(self.vector_dir)
            return self._client

    def close(self) -> None:
        with self._client_lock:
            if self._client is not None:
                self._client.close()
                self._client = None

    def collection(self, db: sqlite3.Connection) -> Any:
        active = get_setting(db, "active_index")
        if not active:
            return None
        row = db.execute("SELECT fingerprint FROM index_generations WHERE name = ? AND status = 'ready'",
                         (active,)).fetchone()
        if row is None or row["fingerprint"] != self.fingerprint:
            return None
        try:
            return self.client().get_collection(active, embedding_function=None)
        except NotFoundError:
            return None

    def retire_unused(self) -> None:
        """保留最近一个已退役集合，其余集合由后台回收。"""
        with self.database.connection() as db:
            rows = db.execute(
                """SELECT name FROM index_generations WHERE status IN ('failed', 'building')
                   UNION ALL SELECT name FROM (
                       SELECT name FROM index_generations WHERE status = 'retired'
                       ORDER BY created_at DESC LIMIT -1 OFFSET 1
                   )"""
            ).fetchall()
        for row in rows:
            try:
                self.client().delete_collection(row["name"])
            except NotFoundError:
                pass
            with self.database.connection(write=True) as db:
                db.execute("DELETE FROM index_generations WHERE name = ?", (row["name"],))

    def _put(
        self, collection: Any, rows: list[dict[str, Any]], queue: TaskQueue, task_id: str,
    ) -> int | None:
        dimension = None
        for start in range(0, len(rows), 100):
            queue.stage(task_id, "构建向量索引", start, len(rows))
            batch = rows[start:start + 100]
            ids = [row["chunk_id"] for row in batch]
            vectors = self.embedder.embed_texts([search_text(row) for row in batch])
            dimension = len(vectors[0])
            collection.upsert(ids=ids, embeddings=vectors,
                              metadatas=[{"processing": row["processing_id"]} for row in batch])
            if set(collection.get(ids=ids, include=[])["ids"]) != set(ids):
                raise RuntimeError("索引记录校验失败")
        return dimension

    def rebuild(self, task: KnowledgeTask, queue: TaskQueue) -> None:
        with self.lock:
            with self.database.connection() as db:
                rows = indexable_chunks(db)
                collection = self.collection(db) if task.payload.get("mode") == "incremental" else None
            if collection is not None:
                expected = {row["chunk_id"] for row in rows}
                existing = set(collection.get(include=[])["ids"])
                self._put(collection, [row for row in rows if row["chunk_id"] not in existing], queue, task.id)
                if not expected <= set(collection.get(include=[])["ids"]):
                    raise RuntimeError("增量索引校验失败")
                with self.database.connection(write=True) as db:
                    queue.complete(db, task.id, f"已核对 {len(expected)} 个知识块")
                    touch_corpus(db)
                return
            build = self.build(rows, queue, task.id)
            with self.database.connection(write=True) as db:
                self.select(db, build)
                queue.complete(db, task.id, f"已验证并切换 {build.count} 个索引记录")

    def prepare(
        self, rows: list[dict[str, Any]], queue: TaskQueue, task_id: str,
    ) -> IndexBuild | None:
        with self.database.connection() as db:
            collection = self.collection(db)
            existing = indexable_chunks(db) if collection is None else []
        if collection is not None:
            self._put(collection, rows, queue, task_id)
            return None
        combined = {row["chunk_id"]: row for row in existing + rows}
        return self.build(list(combined.values()), queue, task_id)

    def build(self, rows: list[dict[str, Any]], queue: TaskQueue, task_id: str) -> IndexBuild:
        name = f"kb_{uuid4().hex}"
        with self.database.connection(write=True) as db:
            db.execute(
                "INSERT INTO index_generations VALUES (?, ?, NULL, ?, 'building')",
                (name, self.fingerprint, utc_now()),
            )
        try:
            collection = self.client().create_collection(name, embedding_function=None)
            dim = self._put(collection, rows, queue, task_id)
            queue.stage(task_id, "验证索引", len(rows), len(rows))
            expected = {row["chunk_id"] for row in rows}
            if collection.count() != len(expected) or set(collection.get(include=[])["ids"]) != expected:
                raise RuntimeError("全量索引 ID 校验失败")
            if rows and not collection.query(
                query_embeddings=[self.embedder.embed_query(rows[0]["text"])], n_results=1, include=[]
            )["ids"][0]:
                raise RuntimeError("新索引试查询失败")
            return IndexBuild(name, len(expected), dim)
        except Exception:
            with self.database.connection(write=True) as db:
                db.execute("UPDATE index_generations SET status = 'failed' WHERE name = ?", (name,))
            raise

    def select(self, db: sqlite3.Connection, build: IndexBuild) -> None:
        db.execute("UPDATE index_generations SET status = 'retired' WHERE status = 'ready'")
        db.execute("UPDATE index_generations SET status = 'ready', dimensions = ? WHERE name = ?",
                   (build.dimension, build.name))
        set_setting(db, "active_index", build.name)
        touch_corpus(db)

    def remove_chunks(self, ids: list[str]) -> None:
        with self.database.connection() as db:
            names = [row["name"] for row in db.execute("SELECT name FROM index_generations")]
        for name in names:
            try:
                collection = self.client().get_collection(name, embedding_function=None)
            except NotFoundError:
                continue
            for start in range(0, len(ids), 100):
                batch = ids[start:start + 100]
                collection.delete(ids=batch)
                if collection.get(ids=batch, include=[])["ids"]:
                    raise RuntimeError("向量记录清理校验失败")

    def check(self, task: KnowledgeTask, queue: TaskQueue) -> None:
        with self.lock, self.database.connection(write=True) as db:
            rows = indexable_chunks(db)
            expected = {row["chunk_id"] for row in rows}
            collection = self.collection(db)
            if collection is None:
                raise ValueError("当前嵌入配置没有可用索引，请先重建")
            indexed = set(collection.get(include=[])["ids"])
            missing = expected - indexed
            if missing:
                raise ValueError(f"索引缺少 {len(missing)} / {len(expected)} 条记录，请补齐索引")
            queue.complete(
                db, task.id,
                f"已校验 {len(expected)} 条预期记录。额外记录 {len(indexed - expected)} 条，已由检索按文档状态过滤。",
            )
