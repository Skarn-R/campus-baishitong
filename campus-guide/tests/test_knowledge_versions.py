from datetime import date
from io import BytesIO
from pathlib import Path

import pytest

from agent.knowledge.ingestion import DraftIngestion, DraftMetadata
from agent.knowledge.workers import TaskWorker
from kb.database import KnowledgeDatabase
from kb.versions import publish, restore, switch_due, version, withdraw


def test_publication_dates_and_explicit_version_switch(tmp_path: Path) -> None:
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    ingestion = DraftIngestion(database, tmp_path / "originals")
    worker = TaskWorker(ingestion.queue, {"parse": ingestion.process})
    now = date(2026, 12, 15)
    future = date(2027, 1, 1)
    content = "校园卡遗失后，应办理挂失并提交申请。".encode()
    old = ingestion.submit("校园卡办法.txt", BytesIO(content), DraftMetadata("后勤处", now)).version_id
    new = ingestion.submit("校园卡办法.txt", BytesIO(content), DraftMetadata("后勤处", future)).version_id
    assert worker.run_one() and worker.run_one()
    with database.connection(write=True) as db:
        for doc_id, replaces in ((old, None), (new, old)):
            row = version(db, doc_id)
            publish(db, doc_id, row["processing_id"], row["metadata_revision"], replaces, now)
        assert version(db, old)["status"] == "active"
        assert version(db, new)["status"] == "scheduled"
        assert not switch_due(db, now)
        assert switch_due(db, future)
        assert version(db, old)["status"] == "superseded"
        assert version(db, new)["status"] == "active"
        withdraw(db, new, "disabled")
        withdraw(db, new, "disabled")
        assert db.execute("SELECT COUNT(*) FROM knowledge_events WHERE kind = '文档失效'").fetchone()[0] == 1
        withdraw(db, new, "trash")
        assert restore(db, new) == "disabled"
        assert version(db, old)["status"] == "superseded"
        with pytest.raises(ValueError, match="文档已被修改"):
            publish(db, new, version(db, new)["processing_id"], 1, None, future)


def test_skip_expired_replacement(tmp_path):
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    ingestion = DraftIngestion(database, tmp_path / "originals")
    worker = TaskWorker(ingestion.queue, {"parse": ingestion.process})
    today = date(2026, 12, 15)
    old = ingestion.submit("原.txt", BytesIO(b"original"), DraftMetadata("教务处", today)).version_id
    new = ingestion.submit("新.txt", BytesIO(b"replacement"),
                           DraftMetadata("教务处", date(2027, 1, 1), expiration_date=date(2027, 1, 2))).version_id
    assert worker.run_one() and worker.run_one()
    with database.connection(write=True) as db:
        for doc_id, replaces in ((old, None), (new, old)):
            row = version(db, doc_id)
            publish(db, doc_id, row["processing_id"], row["metadata_revision"], replaces, today)
        assert switch_due(db, date(2027, 1, 3))
        assert version(db, old)["status"] == "active"
        assert version(db, new)["status"] == "expired"
