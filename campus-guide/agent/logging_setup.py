# -*- coding: utf-8 -*-
"""日志：控制台可读文本 + 按日 JSON Lines 文件，提供查看与删除能力。

文件命名为 `app-YYYY-MM-DD.log`，每天一个；超过保留天数的文件自动删除。
日志目录由 `.env` 的 `LOG_DIR` 指定（默认 `logs/`），相对路径按项目根目录解析。
"""
from __future__ import annotations

import json
import logging
import re
import sys
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import config

ROOT = Path(__file__).resolve().parents[1]
LOG_NAME = "campus_guide"
_FILE_PATTERN = re.compile(r"^app-(\d{4}-\d{2}-\d{2})\.log$")


def log_dir() -> Path:
    """返回日志目录的绝对路径，并确保目录存在。"""
    path = config.log_dir()
    if not path.is_absolute():
        path = ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path


def _file_name(day: str) -> str:
    return f"app-{day}.log"


def _day_of(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(record.created).strftime("%Y-%m-%d")


def _payload(record: logging.LogRecord) -> dict[str, Any]:
    """把一条日志转成 JSON 结构；应用日志的消息本身就是 JSON。"""
    message = record.getMessage()
    data: dict[str, Any] = {
        "ts": datetime.fromtimestamp(record.created).isoformat(timespec="seconds"),
        "level": record.levelname,
    }
    try:
        parsed = json.loads(message)
    except (ValueError, TypeError):
        parsed = None
    if isinstance(parsed, dict):
        data.update(parsed)
    else:
        data["event"] = "message"
        data["message"] = message
    return data


class DailyJsonFileHandler(logging.Handler):
    """按日期写入 JSON Lines 文件；跨天自动切换，线程安全。"""

    def __init__(self, directory: Path) -> None:
        super().__init__()
        self.directory = directory
        self._date: str | None = None
        self._stream: Any = None
        self._lock = threading.RLock()
        self._retry_at = 0.0

    def pause(self, exc: OSError) -> None:
        try:
            self._close_stream()
        except OSError:
            pass
        # 避免通过同一日志器递归报错。
        if not self._retry_at:
            print(f"WARNING 文件日志不可写，暂仅输出到控制台，30 秒后随新日志重试：{exc}", file=sys.stderr)
        self._retry_at = time.monotonic() + 30

    def _open(self, day: str) -> None:
        self._close_stream()
        path = self.directory / _file_name(day)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._stream = path.open("a", encoding="utf-8")
        self._date = day
        cleanup_old_logs()

    def _close_stream(self) -> None:
        if self._stream is not None:
            try:
                self._stream.close()
            finally:
                self._stream = None
        self._date = None

    def emit(self, record: logging.LogRecord) -> None:
        try:
            day = _day_of(record)
            with self._lock:
                if self._retry_at and time.monotonic() < self._retry_at:
                    return
                if self._date != day or self._stream is None:
                    self._open(day)
                self._stream.write(json.dumps(_payload(record), ensure_ascii=False) + "\n")
                self._stream.flush()
                if self._retry_at:
                    self._retry_at = 0.0
                    print(f"INFO 文件日志已恢复：{self.directory}", file=sys.stderr)
        except OSError as exc:
            with self._lock:
                self.pause(exc)
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def release_file(self, name: str) -> None:
        """删除文件前先关闭正在写入的流（Windows 下不关闭无法删除）。

        注意不能命名为 `release`，那是 logging.Handler 的锁方法。
        """
        with self._lock:
            if self._date and _file_name(self._date) == name:
                self._close_stream()

    def close(self) -> None:
        with self._lock:
            self._close_stream()
        super().close()


_file_handler: DailyJsonFileHandler | None = None


def setup_logging() -> logging.Logger:
    """配置应用日志：控制台可读文本 + 文件 JSON Lines。"""
    global _file_handler
    logger = logging.getLogger(LOG_NAME)
    logger.setLevel(config.log_level())
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(console)

    _file_handler = DailyJsonFileHandler(ROOT / config.log_dir())
    logger.addHandler(_file_handler)
    # 启动时不预先创建当天文件：文件由第一条日志写入时才创建，
    # 避免服务空转一天后后台日志列表里出现空文件。
    return logger


def cleanup_old_logs() -> list[str]:
    """删除超过保留天数的日志文件，返回被删除的文件名。"""
    cutoff = date.today() - timedelta(days=config.log_retention_days())
    removed: list[str] = []
    for path in sorted(log_dir().glob("app-*.log")):
        match = _FILE_PATTERN.match(path.name)
        if not match:
            continue
        try:
            file_day = date.fromisoformat(match.group(1))
        except ValueError:
            continue
        if file_day < cutoff:
            if _file_handler is not None:
                _file_handler.release_file(path.name)
            try:
                path.unlink()
                removed.append(path.name)
            except OSError:
                continue
    return removed


def list_log_files() -> list[dict[str, Any]]:
    """列出日志文件：名称、日期、大小、行数，按日期倒序。"""
    items: list[dict[str, Any]] = []
    for path in log_dir().glob("app-*.log"):
        match = _FILE_PATTERN.match(path.name)
        if not match:
            continue
        try:
            lines = sum(1 for _ in path.open("r", encoding="utf-8", errors="replace"))
            size = path.stat().st_size
        except OSError:
            continue
        items.append({
            "name": path.name,
            "date": match.group(1),
            "size_bytes": size,
            "lines": lines,
        })
    items.sort(key=lambda item: item["date"], reverse=True)
    return items


def storage_info() -> dict[str, Any]:
    """日志目录概况，供后台展示。"""
    files = list_log_files()
    return {
        "directory": str(log_dir()),
        "retention_days": config.log_retention_days(),
        "total_size_bytes": sum(item["size_bytes"] for item in files),
        "file_count": len(files),
    }


def _valid_name(name: str) -> str:
    if not _FILE_PATTERN.match(name):
        raise ValueError("日志文件名不合法")
    return name


def _tail_lines(path: Path, limit: int) -> list[str]:
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return list(deque(handle, maxlen=max(1, limit)))


def read_log_file(
    name: str,
    limit: int = 200,
    levels: list[str] | None = None,
    event: str | None = None,
    keyword: str | None = None,
) -> dict[str, Any]:
    """读取指定日志文件的最近 N 行并按条件筛选。"""
    name = _valid_name(name)
    path = log_dir() / name
    if not path.exists():
        raise KeyError("日志文件不存在")
    wanted = {level.upper() for level in (levels or []) if level}
    entries: list[dict[str, Any]] = []
    total = 0
    for line in _tail_lines(path, limit):
        line = line.strip()
        if not line:
            continue
        total += 1
        try:
            data = json.loads(line)
        except ValueError:
            entries.append({"ts": "", "level": "", "event": "raw", "fields": {"message": line}})
            continue
        level = str(data.get("level", ""))
        event_name = str(data.get("event", ""))
        if wanted and level.upper() not in wanted:
            continue
        if event and event.casefold() not in event_name.casefold():
            continue
        if keyword and keyword.casefold() not in line.casefold():
            continue
        fields = {key: value for key, value in data.items() if key not in ("ts", "level", "event")}
        entries.append({"ts": data.get("ts", ""), "level": level, "event": event_name, "fields": fields})
    return {"name": name, "scanned": total, "returned": len(entries), "entries": entries}


def delete_log_file(name: str) -> None:
    """删除单个日志文件；正在写入的当天文件会先关闭再删。"""
    name = _valid_name(name)
    path = log_dir() / name
    if not path.exists():
        raise KeyError("日志文件不存在")
    if _file_handler is not None:
        _file_handler.release_file(name)
    path.unlink()


def clear_log_files() -> int:
    """删除全部日志文件，返回删除数量。"""
    deleted = 0
    for item in list_log_files():
        try:
            delete_log_file(item["name"])
            deleted += 1
        except (KeyError, OSError):
            continue
    return deleted
