"""知识库迁移、历史引用及原件完整性验证。"""
from __future__ import annotations

import json
import os
import sqlite3
import stat
from io import BytesIO
from pathlib import Path

import pytest

import config
from kb.database import KnowledgeDatabase
from kb.files import FileSizeError, store_original


def test_database_path_is_project_relative_and_wal_survives_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "主项目"
    monkeypatch.setattr(config, "ROOT", project)
    monkeypatch.setenv("KB_DATABASE_PATH", "data/资料.sqlite3")
    monkeypatch.chdir(tmp_path)
    path = project / "data/资料.sqlite3"
    database = KnowledgeDatabase(config.kb_database_path())
    assert database.path == path
    assert not path.parent.exists()
    with database.owner():
        database.initialize()
        with database.connection(write=True) as db:
            db.execute("INSERT INTO documents VALUES ('document', '2026-12-15')")
            assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"

    before = path.read_bytes()
    monkeypatch.setenv("KB_DATABASE_PATH", str(path))
    reopened = KnowledgeDatabase(config.kb_database_path())
    with reopened.owner():
        reopened.initialize()
        with reopened.connection() as db:
            assert db.execute("SELECT id FROM documents").fetchone()[0] == "document"
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert path.read_bytes() == before


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_database_reports_conflicting_path(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / "knowledge.sqlite3"
    blocked = path.with_name(path.name + suffix)
    blocked.mkdir()
    database = KnowledgeDatabase(path)
    with pytest.raises(RuntimeError, match="检查文件路径") as failure:
        database.initialize()
    assert str(blocked) in str(failure.value)
    assert "KB_DATABASE_PATH" in str(failure.value)
    assert blocked.is_dir()
    blocked.rmdir()
    database.initialize()


def test_database_reports_blocked_parent(tmp_path: Path) -> None:
    parent = tmp_path / "data"
    parent.write_text("原有文件", encoding="utf-8")
    with pytest.raises(RuntimeError, match="准备数据库目录") as failure:
        KnowledgeDatabase(parent / "knowledge.sqlite3").initialize()
    assert str(parent) in str(failure.value)
    assert parent.read_text(encoding="utf-8") == "原有文件"


def test_initialized_readonly_database_fails_startup_without_writing(tmp_path: Path) -> None:
    path = tmp_path / "knowledge.sqlite3"
    database = KnowledgeDatabase(path)
    database.initialize()
    before = path.read_bytes()
    mode = path.stat().st_mode
    path.chmod(stat.S_IREAD)
    try:
        if os.access(path, os.W_OK):
            pytest.skip("当前账户能够写入只读文件")
        with pytest.raises(RuntimeError) as failure:
            database.initialize()
        cause = failure.value.__cause__
        assert isinstance(cause, sqlite3.OperationalError)
        assert cause.sqlite_errorname.startswith("SQLITE_READONLY")
        assert str(path) in str(failure.value)
        assert path.read_bytes() == before
    finally:
        path.chmod(mode)
    database.initialize()


def test_database_upgrade_preserves_historical_preview(tmp_path: Path) -> None:
    from kb.repositories import historical_citation

    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    with database.connection(write=True) as db:
        # 恢复到 005 的实际结构，再执行后续迁移。
        db.execute("DROP TABLE guide_matters")
        db.execute("DROP TABLE publication_batch_items")
        db.execute("DROP TABLE publication_batches")
        for name in ("batch_versions", "batch_titles", "version_tasks"):
            db.execute(f"DROP INDEX {name}")
        db.execute("DROP TABLE metadata_extractions")
        db.execute("ALTER TABLE document_versions DROP COLUMN metadata_sources")
        db.execute("ALTER TABLE processing_revisions ADD COLUMN legacy_text TEXT")
        db.execute("ALTER TABLE document_versions ADD COLUMN legacy_name TEXT")
        db.execute("PRAGMA user_version = 5")
        db.execute("INSERT INTO documents VALUES ('document', '2026-12-15')")
        db.execute("""INSERT INTO document_versions
                   (id, document_id, status, created_at, processing_id)
                   VALUES ('version', 'document', 'active', '2026-12-15', 'revision')""")
        db.execute("""INSERT INTO processing_revisions
                   (id, version_id, created_at, legacy_text, published_at)
                   VALUES ('revision', 'version', '2026-12-15', '历史原文', '2026-12-15')""")
        db.execute("""INSERT INTO chunks (id, processing_id, sequence, section_path, text)
                   VALUES ('old-chunk', 'revision', 0, '', '历史引用')""")
    database.initialize()
    with database.connection() as db:
        preview = db.execute("SELECT data FROM document_blocks").fetchone()
        assert json.loads(preview["data"])["text"] == "历史原文"
        citation = historical_citation(db, "old-chunk")
        assert citation is not None and citation["snippet"] == "历史引用"
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
        assert db.execute("SELECT metadata_sources FROM document_versions").fetchone()[0] == "{}"


def test_extraction_follows_processing_revision(tmp_path: Path) -> None:
    from datetime import date

    from kb.metadata.extractor import extract
    from kb.metadata.storage import copy_extraction, load_extraction, save_extraction
    from kb.structure import Block

    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    result = extract([Block("paragraph", "失效日期：2020-01-01")], "文件.txt", date(2026, 12, 15))
    with database.connection(write=True) as db:
        db.execute("INSERT INTO documents VALUES ('doc', '2026-12-15')")
        db.execute("""INSERT INTO document_versions (id, document_id, status, created_at)
                      VALUES ('v','doc','review','2026-12-15')""")
        db.executemany("""INSERT INTO processing_revisions (id, version_id, created_at)
                          VALUES (?, 'v', '2026-12-15')""", [("a",), ("b",)])
        save_extraction(db, "a", result)
        copy_extraction(db, "a", "b")
        assert load_extraction(db, "b") == result
        db.execute("DELETE FROM processing_revisions WHERE version_id='v'")
        assert db.execute("SELECT COUNT(*) FROM metadata_extractions").fetchone()[0] == 0


def test_failed_transaction_cannot_commit_partial_metadata(tmp_path: Path) -> None:
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    database.initialize()
    with pytest.raises(RuntimeError, match="模拟中止"):
        with database.connection(write=True) as db:
            db.execute("INSERT INTO documents VALUES ('document', '2026-12-15')")
            raise RuntimeError("模拟中止")
    database.initialize()
    with database.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0


def test_original_stream_limit_and_content_address(tmp_path: Path) -> None:
    with pytest.raises(FileSizeError):
        store_original(tmp_path, BytesIO(b"1234"), ".txt", limit=3)
    assert list(tmp_path.iterdir()) == []
    one = store_original(tmp_path, BytesIO(b"1234"), ".txt", limit=4)
    two = store_original(tmp_path, BytesIO(b"1234"), ".TXT", limit=4)
    assert one == two
    assert list(tmp_path.iterdir()) == [tmp_path / one.storage_name]


def test_only_one_knowledge_owner_can_recover_jobs(tmp_path: Path) -> None:
    database = KnowledgeDatabase(tmp_path / "knowledge.sqlite3")
    with database.owner():
        with pytest.raises(RuntimeError, match="知识库已由"):
            with database.owner():
                pytest.fail("不应同时取得锁")
    with database.owner():
        assert database.path.with_suffix(".sqlite3.owner").exists()
