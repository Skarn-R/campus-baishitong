from datetime import date
from io import BytesIO
from pathlib import Path
from threading import Event, Thread

import pytest

from agent.knowledge.indexing import get_setting
from agent.knowledge.ingestion import DraftMetadata
from agent.knowledge.service import KnowledgeService
from kb import notices, versions
from kb.database import KnowledgeDatabase


def test_publication_expires_during_index_preparation(monkeypatch):
    service = KnowledgeService.from_config()
    monkeypatch.setattr(versions, "business_date", lambda: date(2026, 12, 15))
    try:
        draft = service.submit("制度.txt", BytesIO("校园卡补办制度".encode()),
                               DraftMetadata("教务处", date(2026, 12, 1), expiration_date=date(2026, 12, 16)))
        assert service.worker.run_one()
        with service.database.connection() as db:
            row = versions.version(db, draft.version_id)
        prepare = service.index.prepare

        def prepare_at_midnight(*args):
            result = prepare(*args)
            monkeypatch.setattr(versions, "business_date", lambda: date(2026, 12, 16))
            return result

        monkeypatch.setattr(service.index, "prepare", prepare_at_midnight)
        task = service.submit_job("publish", draft.version_id, {
            "processing_id": row["processing_id"], "revision": row["metadata_revision"],
        })
        assert service.worker.run_one()
        assert service.queue.get(task)["status"] == "failed"
        assert "已过期" in service.queue.get(task)["message"]
        assert service.current_chunks() == []
        with service.database.connection() as db:
            assert versions.version(db, draft.version_id)["status"] == "review"
            name = db.execute("SELECT name FROM index_generations").fetchone()[0]
        assert service.index.client().get_collection(name, embedding_function=None).count() == 0
    finally:
        service.close()


def test_failed_rebuild_preserves_live_index_and_purge_keeps_tombstone(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(notices, "NOTICES_PATH", tmp_path / "notices.json")
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    service = KnowledgeService(database, tmp_path / "originals", tmp_path / "chroma")
    draft = service.submit(
        "校园卡办法.txt", BytesIO("校园卡遗失后须尽快办理挂失并申请补办。".encode()),
        DraftMetadata("后勤处", date(2020, 1, 1)),
    )
    assert service.worker.run_one()
    assert service.current_chunks() == []
    with database.connection() as db:
        row = versions.version(db, draft.version_id)
    publish = service.submit_job("publish", draft.version_id, {
        "processing_id": row["processing_id"], "revision": row["metadata_revision"],
    })
    assert service.worker.run_one()
    assert service.queue.get(publish)["status"] == "completed"
    service.maintain()
    assert len(notices.list_notices()) == 1
    with database.connection() as db:
        live_index = get_setting(db, "active_index")
    hits = service.search("校园卡挂失", 5, mode="vector_only")
    chunk = hits[0]["chunk_id"]

    def unavailable(*args, **kwargs):
        raise RuntimeError("模拟向量失败")

    with monkeypatch.context() as patched:
        patched.setattr(service.index.embedder, "embed_texts", unavailable)
        rebuild = service.submit_job("index", None, {"mode": "full"})
        assert service.worker.run_one()
        assert service.queue.get(rebuild)["status"] == "failed"
    with database.connection() as db:
        assert get_setting(db, "active_index") == live_index
    assert service.search("校园卡挂失", 5, mode="vector_only")[0]["chunk_id"] == chunk
    building, release, withdrawn = Event(), Event(), Event()
    embed = service.index.embedder.embed_texts

    def delayed(texts):
        building.set()
        assert release.wait(10)
        return embed(texts)

    def withdraw():
        service.set_status(draft.version_id, "trash")
        withdrawn.set()

    with monkeypatch.context() as patched:
        patched.setattr(service.index.embedder, "embed_texts", delayed)
        rebuild = service.submit_job("index", None, {"mode": "full"})
        worker = Thread(target=service.worker.run_one)
        admin = Thread(target=withdraw)
        worker.start()
        try:
            assert building.wait(5)
            admin.start()
            assert withdrawn.wait(3)
            assert service.search("校园卡挂失", 5) == []
        finally:
            release.set()
            worker.join()
            if admin.ident is not None:
                admin.join()
        assert service.queue.get(rebuild)["status"] == "completed"
    assert not service.live([chunk])
    assert service.search("校园卡挂失", 5) == []
    purge = service.submit_job("purge", draft.version_id, {})
    assert service.worker.run_one()
    assert service.queue.get(purge)["status"] == "completed"
    with database.connection() as db:
        assert versions.version(db, draft.version_id)["status"] == "purged"
        assert db.execute("SELECT version_id FROM citation_tombstones WHERE chunk_id=?", (chunk,)).fetchone()[0] == draft.version_id
        assert db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
    assert len(list(service.originals.iterdir())) == 0
    service.close()


def test_startup_rebuilds_when_restored_vector_directory_is_empty(tmp_path: Path):
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    service = KnowledgeService(database, tmp_path / "originals", tmp_path / "first-index")
    receipt = service.submit("登记规定.txt", BytesIO("登记业务需要提交表单。".encode()),
                             DraftMetadata("教务处", date(2020, 1, 1)))
    try:
        assert service.worker.run_one()
        with database.connection() as db:
            row = versions.version(db, receipt.version_id)
        task = service.submit_job("publish", receipt.version_id, {
            "processing_id": row["processing_id"], "revision": row["metadata_revision"],
        })
        assert service.worker.run_one()
        assert service.queue.get(task)["status"] == "completed"
    finally:
        service.close()

    restored = KnowledgeService(database, tmp_path / "originals", tmp_path / "fresh-index")
    try:
        restored.prepare_startup()
        assert restored.worker.run_one()
        assert restored.queue.list()[0]["status"] == "completed"
        assert restored.search("登记业务", 1, mode="vector_only")
    finally:
        restored.close()
