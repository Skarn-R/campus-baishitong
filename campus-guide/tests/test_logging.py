# -*- coding: utf-8 -*-
"""日志写入、查看、筛选与删除测试。"""
from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from agent import logging_setup as ls
from agent.api import app

client = TestClient(app)


@pytest.fixture()
def log_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把日志目录与保留天数指向临时目录。"""
    monkeypatch.setattr(config, "log_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "log_retention_days", lambda: 14)
    return tmp_path


def _write_log(directory: Path, day: str, entries: list[dict]) -> Path:
    path = directory / f"app-{day}.log"
    path.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries),
        encoding="utf-8",
    )
    return path


def _entry(event: str, level: str = "INFO", **fields) -> dict:
    return {"ts": f"{date.today().isoformat()}T10:00:00", "level": level, "event": event, **fields}


def test_handler_writes_json_lines(log_dir: Path) -> None:
    handler = ls.DailyJsonFileHandler(log_dir)
    test_logger = logging.getLogger("campus_guide_test_handler")
    test_logger.addHandler(handler)
    test_logger.setLevel(logging.INFO)
    test_logger.propagate = False
    try:
        test_logger.info(json.dumps({"event": "request", "path": "/api/health"}, ensure_ascii=False))
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    path = log_dir / f"app-{date.today().isoformat()}.log"
    assert path.exists()
    row = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert row["event"] == "request"
    assert row["path"] == "/api/health"
    assert row["level"] == "INFO"
    assert "ts" in row


def test_setup_logging_does_not_create_file_until_first_write(log_dir: Path) -> None:
    """启动时不应预建当天日志文件；只有真正写入时才创建。"""
    logger = ls.setup_logging()
    target = log_dir / f"app-{date.today().isoformat()}.log"
    assert not target.exists(), "启动后不应存在空日志文件"

    logger.info(json.dumps({"event": "request", "path": "/api/health"}, ensure_ascii=False))
    assert target.exists(), "写入后应创建当天文件"
    assert len(target.read_text(encoding="utf-8").strip().splitlines()) == 1


def test_list_read_filter_and_delete(log_dir: Path) -> None:
    today = date.today().isoformat()
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    _write_log(log_dir, yesterday, [_entry("request", path="/old")])
    _write_log(log_dir, today, [
        _entry("request", path="/api/ask"),
        _entry("retrieval_insufficient", "WARNING", hits=0),
        _entry("llm_failed_fallback", "ERROR", detail="timeout"),
    ])

    files = ls.list_log_files()
    assert [item["date"] for item in files] == [today, yesterday]
    assert files[0]["lines"] == 3
    assert files[0]["size_bytes"] > 0

    info = ls.storage_info()
    assert info["file_count"] == 2
    assert info["retention_days"] == 14

    all_rows = ls.read_log_file(f"app-{today}.log")
    assert all_rows["scanned"] == 3 and all_rows["returned"] == 3

    warnings = ls.read_log_file(f"app-{today}.log", levels=["WARNING", "ERROR"])
    assert {row["level"] for row in warnings["entries"]} == {"WARNING", "ERROR"}

    by_event = ls.read_log_file(f"app-{today}.log", event="fallback")
    assert len(by_event["entries"]) == 1

    by_keyword = ls.read_log_file(f"app-{today}.log", keyword="/api/ask")
    assert len(by_keyword["entries"]) == 1

    tail = ls.read_log_file(f"app-{today}.log", limit=1)
    assert tail["scanned"] == 1 and tail["entries"][0]["event"] == "llm_failed_fallback"

    ls.delete_log_file(f"app-{yesterday}.log")
    assert not (log_dir / f"app-{yesterday}.log").exists()

    with pytest.raises(KeyError):
        ls.delete_log_file(f"app-{yesterday}.log")
    with pytest.raises(ValueError):
        ls.delete_log_file("../settings.json")


def test_clear_all_and_retention(log_dir: Path) -> None:
    old = (date.today() - timedelta(days=30)).isoformat()
    recent = (date.today() - timedelta(days=2)).isoformat()
    _write_log(log_dir, old, [_entry("request")])
    _write_log(log_dir, recent, [_entry("request")])

    removed = ls.cleanup_old_logs()
    assert f"app-{old}.log" in removed
    assert not (log_dir / f"app-{old}.log").exists()
    assert (log_dir / f"app-{recent}.log").exists()

    assert ls.clear_log_files() == 1
    assert ls.list_log_files() == []


@pytest.fixture()
def admin_headers(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("ADMIN_PASSWORD", "test-pass")
    token = client.post("/api/admin/login", json={"password": "test-pass"}).json()["token"]
    return {"X-Admin-Token": token}


def test_log_endpoints_require_token(log_dir: Path) -> None:
    assert client.get("/api/admin/logs").status_code in (401, 503)
    assert client.delete("/api/admin/logs").status_code in (401, 503)


def test_log_endpoints_list_read_delete(log_dir: Path, admin_headers: dict[str, str]) -> None:
    today = date.today().isoformat()
    _write_log(log_dir, today, [
        _entry("request", path="/api/ask", status=200),
        _entry("tool_degraded", "WARNING", tool="weather"),
    ])

    listing = client.get("/api/admin/logs", headers=admin_headers).json()
    assert listing["file_count"] == 1
    assert listing["files"][0]["name"] == f"app-{today}.log"
    assert listing["directory"] == str(log_dir)

    content = client.get(
        f"/api/admin/logs/app-{today}.log",
        headers=admin_headers,
        params={"level": "WARNING"},
    ).json()
    assert content["returned"] == 1
    assert content["entries"][0]["event"] == "tool_degraded"
    assert content["entries"][0]["fields"]["tool"] == "weather"

    assert client.get(
        "/api/admin/logs/app-1999-01-01.log", headers=admin_headers
    ).status_code == 404
    assert client.get(
        "/api/admin/logs/bad-name.txt", headers=admin_headers
    ).status_code == 400

    deleted = client.delete(f"/api/admin/logs/app-{today}.log", headers=admin_headers)
    assert deleted.status_code == 200 and deleted.json()["deleted"] == 1
    assert client.delete(f"/api/admin/logs/app-{today}.log", headers=admin_headers).status_code == 404


def test_clear_all_endpoint(log_dir: Path, admin_headers: dict[str, str]) -> None:
    today = date.today().isoformat()
    _write_log(log_dir, today, [_entry("request")])
    response = client.delete("/api/admin/logs", headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["deleted"] == 1
    assert client.get("/api/admin/logs", headers=admin_headers).json()["file_count"] == 0
