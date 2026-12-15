"""冻结预检范围，逐份校验并复用原有的持久化发布队列。"""
from collections import Counter
from hashlib import sha256
import json
import sqlite3
from typing import Any
from uuid import uuid4

from kb import versions
from kb.metadata.storage import load_extraction
from kb.repositories import STATUS_LABELS, list_versions
from kb.tasks import enqueue, utc_now


def check_item(db: sqlite3.Connection, version_id: str, processing: str | None,
               revision: int | None, task_id: str | None = None) -> tuple[str, str, str]:
    try:
        row = versions.version(db, version_id)
    except KeyError:
        return "skipped", "missing", "文档不存在"
    if row["status"] != "review":
        return "skipped", "status", "仅可批量发布待发布的草稿"
    if row["processing_id"] != processing or row["metadata_revision"] != revision:
        return "skipped", "changed", "文档已更新，请重新预检"
    if not processing or not db.execute(
        "SELECT 1 FROM chunks WHERE processing_id=? LIMIT 1", (processing,)
    ).fetchone():
        return "skipped", "empty", "没有可发布的知识块"
    if db.execute(
        """SELECT 1 FROM ingestion_tasks WHERE version_id=? AND status IN ('queued','running')
           AND id IS NOT ? LIMIT 1""", (version_id, task_id),
    ).fetchone():
        return "skipped", "busy", "文档有未完成任务"
    extraction = load_extraction(db, processing)
    validation = versions.validate_metadata(row, processing, extraction, versions.business_date())
    if not validation.can_publish:
        if validation.can_publish_after_confirmation:
            return "review", "conflict", "需逐份核对元数据"
        return "skipped", "invalid", "，".join(validation.issues)
    if (extraction and extraction.title.source in {"extracted", "derived"}
            and extraction.title.value != row["title"]
            and json.loads(row["metadata_sources"]).get("confirmed_processing") != processing):
        return "review", "title", "标题与解析结果不一致，请单独核对"
    # 每次上传都可能产生新的文档组，不能仅按 document_id 排查版本替代。
    if row["supersedes_id"] or db.execute(
        """SELECT 1 FROM document_versions WHERE id<>? AND status IN ('active','scheduled','review')
           AND (document_id=? OR file_id=? OR (title=? AND department=?)) LIMIT 1""",
        (version_id, row["document_id"], row["file_id"], row["title"], row["department"]),
    ).fetchone():
        return "review", "duplicate", "存在同组版本、相同原件或同名同部门文档，请单独核对"
    return "eligible", "ok", "符合批量发布条件"


def ensure_current(db: sqlite3.Connection, version_id: str, data: dict, task_id: str) -> None:
    if data.get("batch_id"):
        state, _, reason = check_item(db, version_id, data["processing_id"], data["revision"], task_id)
        if state != "eligible":
            raise ValueError(reason)


def preview(db: sqlite3.Connection, request_id: str, mode: str, version_ids: list[str],
            filters: dict | None, excluded_ids: list[str]) -> str:
    db.execute("""DELETE FROM publication_batches WHERE submitted_at IS NULL
                  AND julianday(created_at) < julianday('now', '-7 days')""")
    digest = sha256(json.dumps([mode, version_ids, filters, excluded_ids], sort_keys=True).encode()).hexdigest()
    old = db.execute("SELECT * FROM publication_batches WHERE request_id=?", (request_id,)).fetchone()
    if old:
        if old["selection_hash"] != digest:
            raise ValueError("请求标识已用于其他选择范围")
        return old["id"]
    if filters is not None:
        status = filters.get("status")
        if status and status not in STATUS_LABELS:
            raise ValueError("未知的文档状态")
        _, rows = list_versions(db, status=status, query=filters["query"].strip(), limit=-1)
        excluded = set(excluded_ids)
        version_ids = [row["id"] for row in rows if row["id"] not in excluded]
    if not version_ids:
        raise ValueError("当前选择范围没有文档")
    batch_id = uuid4().hex
    db.execute("INSERT INTO publication_batches(id, request_id, selection_hash, created_at) VALUES (?,?,?,?)",
               (batch_id, request_id, digest, utc_now()))
    for key in dict.fromkeys(version_ids):
        row = db.execute("SELECT processing_id, metadata_revision FROM document_versions WHERE id=?", (key,)).fetchone()
        processing, revision = row if row else (None, None)
        verdict = check_item(db, key, processing, revision)
        db.execute("""INSERT INTO publication_batch_items
                      (batch_id,version_id,processing_id,metadata_revision,precheck_status,reason_code,reason)
                      VALUES (?,?,?,?,?,?,?)""", (batch_id, key, processing, revision, *verdict))
    return batch_id


def submit(db: sqlite3.Connection, batch_id: str) -> None:
    batch = db.execute("SELECT submitted_at FROM publication_batches WHERE id=?", (batch_id,)).fetchone()
    if not batch:
        raise KeyError(batch_id)
    if batch["submitted_at"]:
        return
    items = db.execute("SELECT * FROM publication_batch_items WHERE batch_id=? AND precheck_status='eligible'",
                       (batch_id,)).fetchall()
    for item in items:
        key, processing, revision = item["version_id"], item["processing_id"], item["metadata_revision"]
        verdict = check_item(db, key, processing, revision)
        task = None
        if verdict[0] == "eligible":
            task = enqueue(db, "publish", key, {"processing_id": processing, "revision": revision, "batch_id": batch_id})
        db.execute("""UPDATE publication_batch_items SET task_id=?,precheck_status=?,reason_code=?,reason=?
                      WHERE batch_id=? AND version_id=?""", (task, *verdict, batch_id, key))
    db.execute("UPDATE publication_batches SET submitted_at=? WHERE id=?", (utc_now(), batch_id))


def report(db: sqlite3.Connection, batch_id: str, *, details: bool = True) -> dict[str, Any]:
    batch = db.execute("SELECT id,created_at,submitted_at FROM publication_batches WHERE id=?", (batch_id,)).fetchone()
    if not batch:
        raise KeyError(batch_id)
    items = [dict(row) for row in db.execute(
        """SELECT i.*,COALESCE(v.title,v.original_name,i.version_id) AS title,v.department,
                  v.effective_date,v.expiration_date,t.finished_at,
                  COALESCE(i.published_status,t.status,i.precheck_status) AS status,
                  COALESCE(t.message,t.stage,i.reason) AS message
           FROM publication_batch_items i LEFT JOIN ingestion_tasks t ON i.task_id=t.id
           LEFT JOIN document_versions v ON i.version_id=v.id WHERE i.batch_id=? ORDER BY i.rowid""", (batch_id,)
    )]
    counts = Counter(item["status"] for item in items)
    status = "preview"
    if batch["submitted_at"]:
        status = "running" if counts["running"] + counts["queued"] else "finished"
    result = dict(batch, status=status, counts=dict(counts), total=len(items))
    if status == "finished":
        result["finished_at"] = max(item["finished_at"] or batch["submitted_at"] for item in items)
    if details:
        result["items"] = items
    return result
