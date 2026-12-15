"""协调数据库、持久化任务和在线检索。"""
from __future__ import annotations

import logging
from pathlib import Path
from threading import RLock
from typing import Any, BinaryIO

import config
from agent.knowledge import publication
from agent.knowledge.indexing import IndexManager, get_setting, touch_corpus
from agent.knowledge.ingestion import DraftIngestion, DraftMetadata, DraftReceipt
from agent.knowledge.workers import TaskWorker
from kb import notices, versions
from kb.database import KnowledgeDatabase
from kb.repositories import PUBLIC_EFFECTIVE_DATE, STATUS_LABELS, list_versions, live_ids, processing_chunks, public_chunks
from kb.tasks import KnowledgeTask, enqueue
from retrieval.cite import CitationProblem, verify_citations
from retrieval.hybrid import HybridRetriever, SearchHit
from retrieval.rerank import LocalOverlapReranker
from retrieval.service import RetrievalService

logger = logging.getLogger("campus_guide")


class KnowledgeService:
    def __init__(self, database: KnowledgeDatabase, originals: Path, vector_dir: Path) -> None:
        self.database = database
        self.originals = originals
        self.lock = RLock()
        self.index = IndexManager(database, vector_dir, self.lock)
        self.ingestion = DraftIngestion(database, originals)
        self.queue = self.ingestion.queue
        self.worker = TaskWorker(self.queue, {
            "parse": self.ingestion.process, "rechunk": self.ingestion.process, "publish": self._publish,
            "index": self._index, "purge": self._purge,
            "check": lambda task: self.index.check(task, self.queue),
        }, idle=self.maintain)
        self._snapshot_lock = RLock()
        self._snapshot: tuple[str | None, str, RetrievalService] | None = None

    @classmethod
    def from_config(cls, *, database: KnowledgeDatabase | None = None) -> KnowledgeService:
        if database is None:
            database = KnowledgeDatabase(config.kb_database_path())
        database.initialize()
        return cls(database, config.kb_original_dir(), config.kb_vector_dir())

    def prepare_startup(self, *, queue_initial_index: bool = True) -> None:
        """优先提供 BM25，并在向量集合缺失时安排重建。"""
        try:
            self.index.retire_unused()
        except Exception:
            logger.exception("启动时无法清理旧索引，保留已有索引供恢复")
        with self.database.connection(write=True) as db:
            if versions.switch_due(db, versions.business_date()):
                touch_corpus(db)
            if not queue_initial_index or not public_chunks(db):
                return
            try:
                if self.index.collection(db) is not None:
                    return
            except Exception:
                logger.exception("启动时无法读取向量索引，保留关键词检索")
            if not db.execute(
                "SELECT 1 FROM ingestion_tasks WHERE kind='index' AND status IN ('queued','running') LIMIT 1"
            ).fetchone():
                enqueue(db, "index", None, {"mode": "full"})

    def close(self) -> None:
        self.worker.close()
        with self._snapshot_lock:
            self._snapshot = None
            self.index.close()

    def submit(self, name: str, stream: BinaryIO, metadata: DraftMetadata) -> DraftReceipt:
        with self.lock:
            receipt = self.ingestion.submit(name, stream, metadata)
        self.worker.wake()
        return receipt

    def submit_job(self, kind: str, version_id: str | None, payload: dict[str, Any]) -> str:
        with self.database.connection(write=True) as db:
            if version_id:
                row = versions.version(db, version_id)
                if kind == "publish":
                    versions.check_publication(db, version_id, payload["processing_id"], payload["revision"],
                                               payload.get("replaces"), versions.business_date(),
                                               payload.get("confirm_metadata", False))
                if kind == "purge" and row["status"] not in {"trash", "purging"}:
                    raise ValueError("仅能彻底删除回收站中的文档")
                if db.execute(
                    """SELECT 1 FROM ingestion_tasks WHERE kind = ? AND version_id = ?
                       AND status IN ('queued', 'running')""", (kind, version_id),
                ).fetchone():
                    raise ValueError("该文档已有同类任务")
            task = enqueue(db, kind, version_id, payload)
        self.worker.wake()
        return task

    def _index(self, task: KnowledgeTask) -> None:
        self.index.rebuild(task, self.queue)

    def _publish(self, task: KnowledgeTask) -> None:
        version_id = task.version_id
        if not version_id:
            raise ValueError("发布任务未关联文档")
        data = task.payload
        with self.lock:
            with self.database.connection() as db:
                publication.ensure_current(db, version_id, data, task.id)
                version = versions.check_publication(
                    db, version_id, data["processing_id"], data["revision"], data.get("replaces"),
                    versions.business_date(), data.get("confirm_metadata", False),
                )
                rows = processing_chunks(db, version_id, data["processing_id"])
            try:
                prepared = self.index.prepare(rows, self.queue, task.id)
                with self.database.connection(write=True) as db:
                    publication.ensure_current(db, version_id, data, task.id)
                    versions.publish(db, version_id, data["processing_id"], data["revision"],
                                     data.get("replaces"), versions.business_date(), data.get("confirm_metadata", False))
                    if prepared:
                        self.index.select(db, prepared)
                    else:
                        touch_corpus(db)
                    if data.get("batch_id"):
                        db.execute("UPDATE publication_batch_items SET published_status=? WHERE task_id=?",
                                   (versions.version(db, version_id)["status"], task.id))
                    self.queue.complete(db, task.id, "已通过索引校验并提交发布")
            except Exception:
                # 首次发布跨日过期、取消或并发修改时，撤销仅属于该草稿的预写向量。
                if version["status"] == "review":
                    self.index.remove_chunks([row["chunk_id"] for row in rows])
                raise

    def set_status(self, version_id: str, action: str) -> None:
        # 撤回仅依赖 SQLite 状态，不能等待全量向量构建。索引候选会在返回前复核。
        with self.database.connection(write=True) as db:
            if action == "restore":
                versions.restore(db, version_id)
            else:
                versions.withdraw(db, version_id, action)
            touch_corpus(db)
        self.worker.wake()

    def maintain(self) -> None:
        with self.lock:
            self._maintain_locked()

    def _maintain_locked(self) -> None:
        with self.database.connection(write=True) as db:
            if versions.switch_due(db, versions.business_date()):
                touch_corpus(db)
            event = db.execute(
                f"""SELECT e.id AS event_id, e.kind, v.id AS doc_id, v.title, v.department AS dept,
                   {PUBLIC_EFFECTIVE_DATE} AS effective_date,
                   v.source_url, v.status FROM knowledge_events e
                   JOIN document_versions v ON v.id = e.version_id
                   WHERE e.delivered = 0 ORDER BY e.rowid LIMIT 1"""
            ).fetchone()
        if event is None:
            return
        notice = None
        should_send = event["status"] == "active" or (
            event["kind"] == "文档失效" and event["status"] in {"disabled", "expired"}
        )
        if event["kind"] == "撤下关联通知":
            if event["status"] in {"trash", "purging"}:
                notices.remove_document_links(event["doc_id"], purge=False)
            should_send = False
        if should_send:
            notice = notices.add_auto_notice(event["kind"], dict(event), event_id=event["event_id"])
        if notice is None and should_send:
            raise RuntimeError("知识库通知投递失败")
        with self.database.connection(write=True) as db:
            db.execute("UPDATE knowledge_events SET delivered = 1 WHERE id = ?", (event["event_id"],))

    def _purge(self, task: KnowledgeTask) -> None:
        if task.version_id is None:
            raise ValueError("删除任务未关联文档")
        with self.lock:
            self._purge_locked(task, task.version_id)

    def _purge_locked(self, task: KnowledgeTask, version_id: str) -> None:
        with self.database.connection(write=True) as db:
            row = versions.version(db, version_id)
            if row["status"] == "purged":
                self.queue.complete(db, task.id, "文档已彻底删除")
                return
            if row["status"] not in {"trash", "purging"}:
                raise ValueError("文档已离开回收站")
            self.queue.check_cancel(db, task.id)
            db.execute("UPDATE document_versions SET status = 'purging' WHERE id = ?", (version_id,))
            db.execute("UPDATE ingestion_tasks SET stage = '清除索引及原件' WHERE id = ?", (task.id,))
            ids = [entry["id"] for entry in db.execute(
                "SELECT c.id FROM chunks c JOIN processing_revisions p ON c.processing_id=p.id WHERE p.version_id=?",
                (version_id,),
            )]
            file = db.execute(
                """SELECT storage_name FROM document_files f WHERE id = ? AND NOT EXISTS (
                   SELECT 1 FROM document_versions v WHERE v.file_id = f.id AND v.id != ?)""",
                (row["file_id"], version_id),
            ).fetchone()
        self.index.remove_chunks(ids)
        notices.remove_document_links(version_id)
        if file:
            (self.originals / file["storage_name"]).unlink(missing_ok=True)
        with self.database.connection(write=True) as db:
            db.executemany("INSERT OR IGNORE INTO citation_tombstones VALUES (?, ?)",
                           [(chunk_id, version_id) for chunk_id in ids])
            db.execute(
                """UPDATE document_versions SET processing_id=NULL, file_id=NULL, title=NULL, department=NULL,
                   audience='[]', original_name=NULL, source_url=NULL, version_label=NULL,
                   effective_date=NULL, expiration_date=NULL, metadata_sources='{}', status='purged' WHERE id=?""",
                (version_id,),
            )
            db.execute("DELETE FROM processing_revisions WHERE version_id = ?", (version_id,))
            if file:
                db.execute("DELETE FROM document_files WHERE id = ?", (row["file_id"],))
            versions.record(db, version_id, "彻底删除")
            touch_corpus(db)
            self.queue.complete(db, task.id, "在线原件、正文和向量已清除")

    def current_chunks(self) -> list[dict[str, Any]]:
        with self.database.connection() as db:
            return public_chunks(db)

    def public_manifest(self) -> dict[str, Any]:
        with self.database.connection() as db:
            _, rows = list_versions(db, public=True, limit=-1)
            built_at = db.execute(
                "SELECT g.created_at FROM index_generations g WHERE g.status = 'ready'"
            ).fetchone()
        docs = [
            {
                "doc_id": row["id"], "title": row["title"] or "", "file": "", "dept": row["department"],
                "pages": row["pages"], "chunks": row["chunks"], "effective_date": row["effective_date"],
                "status": STATUS_LABELS[row["status"]], "audience": row["audience"],
                "uploaded_at": row["uploaded_at"], "original_file": None,
            }
            for row in rows
        ]
        return {"docs": docs, "chunks": sum(row["chunks"] for row in docs),
                "built_at": built_at["created_at"] if built_at else None, "errors": []}

    def overview(self) -> dict[str, Any]:
        with self.database.connection() as db:
            states = {row["status"]: row["n"] for row in db.execute(
                "SELECT status, COUNT(*) AS n FROM document_versions GROUP BY status"
            )}
            return {
                "documents_by_status": states,
                "public_chunks": len(public_chunks(db)),
                "original_bytes": db.execute("SELECT COALESCE(SUM(size_bytes), 0) FROM document_files").fetchone()[0],
                "failed_tasks": db.execute("SELECT COUNT(*) FROM ingestion_tasks WHERE status='failed'").fetchone()[0],
                "pending_notices": db.execute("SELECT COUNT(*) FROM knowledge_events WHERE delivered=0").fetchone()[0],
            }

    def live(self, ids: list[str]) -> set[str]:
        with self.database.connection() as db:
            return live_ids(db, ids)

    def retrieval(self) -> RetrievalService:
        with self._snapshot_lock, self.database.connection() as db:
            key = get_setting(db, "corpus_revision"), versions.business_date().isoformat()
            if self._snapshot is not None and self._snapshot[:2] == key:
                return self._snapshot[2]
            try:
                collection = self.index.collection(db)
            except Exception:
                logger.exception("向量索引不可用，使用 BM25")
                collection = None
            retriever = HybridRetriever(
                public_chunks(db), self.index.embedder, collection, LocalOverlapReranker(),
                config.recall_n(), config.rrf_k(),
                enriched=True, semantic=self.index.provider == "bge",
            )
            service = RetrievalService(retriever)
            self._snapshot = (*key, service)
            return service

    def search(
        self, query: str, top_k: int, filters: dict[str, Any] | None = None, mode: str | None = None,
    ) -> list[SearchHit]:
        results = self.retrieval().search(query, top_k, filters, mode)
        valid = self.live([item["chunk_id"] for item in results])
        return [item for item in results if item["chunk_id"] in valid]

    def verify(self, answer: str, citations: dict[int, str]) -> list[CitationProblem]:
        """兼容问答与检索服务共用同一套引用核验规则。"""
        return verify_citations(answer, citations)
