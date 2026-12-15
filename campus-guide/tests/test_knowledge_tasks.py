"""持久化任务、原子提交与恢复测试。"""
from datetime import date
from io import BytesIO
from pathlib import Path

import pytest

from kb.database import KnowledgeDatabase
from kb.tasks import TaskCancelled, TaskQueue, enqueue
from agent.knowledge.ingestion import DraftIngestion, DraftMetadata
from agent.knowledge.workers import TaskWorker


def test_knowledge_tasks_recover_and_retry(tmp_path: Path) -> None:
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    queue = TaskQueue(database)
    with database.connection(write=True) as db:
        task = enqueue(db, "parse", None, {"format": "txt"})
        cancelled = enqueue(db, "parse", None, {})
    queue.cancel(cancelled)
    assert queue.claim().id == task
    queue.stage(task, "解析中", 1, 2)
    queue.recover()
    assert queue.claim().payload == {"format": "txt"}
    queue.cancel(task)
    with pytest.raises(TaskCancelled):
        with database.connection(write=True) as db:
            queue.complete(db, task, "不应成功")
    queue.recover()
    assert queue.get(task)["status"] == "cancelled"
    queue.retry(task)
    assert queue.claim().id == task
    with database.connection(write=True) as db:
        queue.complete(db, task, "已保存")
    assert queue.get(task)["attempts"] == 3
    assert queue.get(task)["status"] == "completed"
    assert queue.claim() is None


def test_worker_prepares_reusable_draft_and_excludes_invalid_content(tmp_path: Path) -> None:
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    ingestion = DraftIngestion(database, tmp_path / "originals")
    worker = TaskWorker(ingestion.queue, {"parse": ingestion.process})
    meta = DraftMetadata("教务处", date(2026, 12, 15))
    body = "申请缓考须提交申请表及相应的证明材料。".encode()
    draft = ingestion.submit("测试办法.txt", BytesIO(body), meta)
    duplicate = ingestion.submit("另一个名称.txt", BytesIO(body), meta)
    invalid = ingestion.submit("测试.txt", BytesIO(b" \n"), meta)
    assert not draft.duplicate and duplicate.duplicate
    assert worker.run_one() and worker.run_one() and worker.run_one()
    assert not worker.run_one()
    assert ingestion.queue.get(draft.task_id)["status"] == "completed"
    assert ingestion.queue.get(invalid.task_id)["status"] == "failed"
    with database.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM document_files").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM document_versions WHERE status = 'active'").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM document_versions WHERE status = 'review'").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 2


def test_upload_day_reparse_and_rechunk(tmp_path: Path, monkeypatch):
    from kb.metadata.storage import load_extraction
    from kb.versions import version

    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    ingestion = DraftIngestion(database, tmp_path / "originals")
    worker = TaskWorker(ingestion.queue, {"parse": ingestion.process, "rechunk": ingestion.process})
    text = "发布部门：教务处\n有效期至2028年12月31日\n本文件用于课程管理。"
    draft = ingestion.submit("课程.txt", BytesIO(text.encode()), DraftMetadata())
    with database.connection(write=True) as db:
        db.execute("UPDATE document_versions SET uploaded_at='2026-12-14T17:00:00+00:00'")
    assert worker.run_one()
    with database.connection(write=True) as db:
        row = version(db, draft.version_id)
        assert (row["department"], row["effective_date"], row["expiration_date"]) == (
            "教务处", "2026-12-15", "2029-01-01")
        first = load_extraction(db, row["processing_id"])
        db.execute("UPDATE document_versions SET department='人工修正'")
        enqueue(db, "parse", draft.version_id, {})
    assert worker.run_one()
    with database.connection(write=True) as db:
        row = version(db, draft.version_id)
        assert row["department"] == "人工修正"
        enqueue(db, "rechunk", draft.version_id, {"processing_id": row["processing_id"]})
    monkeypatch.setattr("agent.knowledge.ingestion.extract", lambda *args, **kw: pytest.fail("切块不重复解析"))
    assert worker.run_one()
    with database.connection() as db:
        current = version(db, draft.version_id)
        assert current["processing_id"] != row["processing_id"]
        assert load_extraction(db, current["processing_id"]) == first


def test_manual_title_survives_parse_and_reparse(tmp_path):
    from kb.metadata.storage import load_extraction
    from kb.versions import version

    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    ingestion = DraftIngestion(database, tmp_path / "originals")
    worker = TaskWorker(ingestion.queue, {"parse": ingestion.process})
    draft = ingestion.submit("资料.txt", BytesIO("标题：原始标题\n一、申请条件".encode()),
                             DraftMetadata(title="管理员标题"))
    assert worker.run_one()
    with database.connection(write=True) as db:
        enqueue(db, "parse", draft.version_id, {})
    assert worker.run_one()
    with database.connection() as db:
        row = version(db, draft.version_id)
        assert row["title"] == "管理员标题"
        assert load_extraction(db, row["processing_id"]).title.value == "原始标题"
