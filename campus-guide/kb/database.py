"""知识库 SQLite 连接、事务和结构升级。"""
from __future__ import annotations

import sqlite3
import stat
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path


class KnowledgeDatabase:
    """连接以操作为单位打开，写事务使用 SQLite 单写入机制。"""

    def __init__(self, path: Path) -> None:
        try:
            self.path = path.resolve()
        except (OSError, RuntimeError) as exc:
            raise RuntimeError(f"无法解析知识库路径 {path}，请检查 KB_DATABASE_PATH：{exc}") from exc

    @contextmanager
    def _startup_step(self, action: str, path: Path) -> Iterator[None]:
        try:
            yield
        except (OSError, sqlite3.Error) as exc:
            code = getattr(exc, "sqlite_errorname", None)
            detail = f"{code}：{exc}" if code else str(exc)
            raise RuntimeError(
                f"知识库{action}失败：{path}（{detail}）。"
                f"请检查 KB_DATABASE_PATH（{self.path}）及后端运行账户的文件和目录权限。"
                "SQLite 需要在数据库同目录创建、读写和删除 -wal、-shm、-journal 文件。"
            ) from exc

    def _prepare_directory(self) -> None:
        with self._startup_step("准备数据库目录", self.path.parent):
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def _check_file(self, path: Path) -> None:
        with self._startup_step("检查文件路径", path):
            try:
                mode = path.stat().st_mode
            except FileNotFoundError:
                return
            if not stat.S_ISREG(mode):
                raise OSError("该路径已被占用，必须指向普通文件")

    @contextmanager
    def owner(self) -> Iterator[None]:
        """阻止多个后端进程同时恢复及处理同一知识库任务。"""
        self._prepare_directory()
        lock_path = self.path.with_name(self.path.name + ".owner")
        self._check_file(lock_path)
        with self._startup_step("打开进程锁", lock_path):
            connection = sqlite3.connect(lock_path, timeout=0, isolation_level=None)
        with closing(connection) as lock:
            with self._startup_step("获取进程锁", lock_path):
                try:
                    lock.execute("BEGIN EXCLUSIVE")
                except sqlite3.OperationalError as exc:
                    if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                        raise
                    raise RuntimeError("知识库已由另一个后端或维护进程占用") from exc
            try:
                yield
            finally:
                lock.rollback()

    @contextmanager
    def connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=10, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def initialize(self) -> None:
        self._prepare_directory()
        self._check_file(self.path)
        for suffix in ("-wal", "-shm", "-journal"):
            self._check_file(self.path.with_name(self.path.name + suffix))
        with self._startup_step("启用 WAL", self.path), closing(sqlite3.connect(self.path, timeout=10)) as db:
            mode = db.execute("PRAGMA journal_mode = WAL").fetchone()[0]
            if mode != "wal":
                raise OSError(f"SQLite 返回的日志模式为 {mode}，请使用支持 WAL 的本地磁盘目录")
        migrations = sorted(Path(__file__).with_name("database_migrations").glob("*.sql"))
        with self._startup_step("验证写入并升级结构", self.path), self.connection(write=True) as db:
            current = db.execute("PRAGMA user_version").fetchone()[0]
            if current > len(migrations):
                raise RuntimeError("知识库数据库由更高版本的程序创建")
            if current == len(migrations):
                # 只读数据库也可能成功执行 BEGIN IMMEDIATE，必须实际尝试写入。
                db.execute(f"PRAGMA user_version = {current}")
                db.rollback()
                return
            for version, script in enumerate(migrations, 1):
                if version <= current:
                    continue
                statement = ""
                for line in script.read_text(encoding="utf-8").splitlines(keepends=True):
                    statement += line
                    if sqlite3.complete_statement(statement):
                        db.execute(statement)
                        statement = ""
                if statement.strip():
                    raise RuntimeError(f"数据库迁移脚本包含不完整的语句：{script.name}")
                db.execute(f"PRAGMA user_version = {version}")
