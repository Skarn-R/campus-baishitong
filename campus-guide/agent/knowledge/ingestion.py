"""原件登记和可恢复的草稿处理流程。"""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import config
from kb.database import KnowledgeDatabase
from kb.files import store_original
from kb.metadata.extractor import extract
from kb.metadata.models import FIELDS, Extraction, MetadataSources
from kb.metadata.storage import copy_extraction, load_extraction, save_extraction
from kb.quality import validate_coverage
from kb.structure import Block, ParsedDocument, parse_structure
from kb.structured_chunks import build_chunk_id, split_blocks
from kb.tasks import KnowledgeTask, TaskQueue, enqueue, utc_now


@dataclass(frozen=True)
class DraftMetadata:
    department: str = ""
    effective_date: date | None = None
    title: str | None = None
    audience: tuple[str, ...] = ()
    source_url: str | None = None
    expiration_date: date | None = None

    def __post_init__(self) -> None:
        if self.title is not None and not 1 <= len(self.title.strip()) <= 300:
            raise ValueError("文档标题须为 1 至 300 字")
        if len(self.department.strip()) > 120:
            raise ValueError("发布部门不能超过 120 字")
        if self.source_url:
            url = urlsplit(self.source_url)
            if url.scheme not in {"http", "https"} or not url.hostname or url.username is not None:
                raise ValueError("来源链接须为 HTTP 或 HTTPS 地址")


@dataclass(frozen=True)
class DraftReceipt:
    version_id: str
    task_id: str
    duplicate: bool


class DraftIngestion:
    def __init__(
        self, database: KnowledgeDatabase, originals: Path, wake: Callable[[], None] | None = None,
    ) -> None:
        self.database = database
        self.originals = originals
        self.queue = TaskQueue(database)
        self.wake = wake

    def submit(self, name: str, stream: BinaryIO, metadata: DraftMetadata) -> DraftReceipt:
        name = Path(name.replace("\\", "/")).name
        if not name:
            raise ValueError("文件名不能为空")
        original = store_original(self.originals, stream, Path(name).suffix, config.kb_max_file_bytes())
        document_id, version_id = uuid4().hex, uuid4().hex
        now = utc_now()
        sources = MetadataSources()
        for field in FIELDS:
            if getattr(metadata, field):
                sources.sources[field] = "manual"
        with self.database.connection(write=True) as db:
            duplicate = db.execute("SELECT 1 FROM document_files WHERE id = ?", (original.id,)).fetchone() is not None
            db.execute(
                """INSERT OR IGNORE INTO document_files (id, suffix, storage_name, size_bytes)
                   VALUES (?, ?, ?, ?)""",
                (original.id, original.suffix, original.storage_name, original.size_bytes),
            )
            db.execute("INSERT INTO documents (id, created_at) VALUES (?, ?)", (document_id, now))
            db.execute(
                """INSERT INTO document_versions (
                   id, document_id, file_id, original_name, title, department, audience, effective_date,
                   source_url, status, created_at, uploaded_at, expiration_date, metadata_sources
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?)""",
                (version_id, document_id, original.id, name, metadata.title, metadata.department.strip() or None,
                 json.dumps(metadata.audience, ensure_ascii=False),
                 metadata.effective_date.isoformat() if metadata.effective_date else None,
                 metadata.source_url, now, now, metadata.expiration_date.isoformat() if metadata.expiration_date else None,
                 sources.model_dump_json()),
            )
            task_id = enqueue(db, "parse", version_id, {})
        if self.wake:
            self.wake()
        return DraftReceipt(version_id, task_id, duplicate)

    def _load_draft(self, version_id: str) -> sqlite3.Row:
        with self.database.connection() as db:
            row = db.execute(
                """SELECT v.*, f.storage_name FROM document_versions v
                   JOIN document_files f ON v.file_id = f.id WHERE v.id = ?""", (version_id,),
            ).fetchone()
        if row is None or row["status"] not in {"draft", "review", "active", "disabled"}:
            raise ValueError("当前文档状态不支持重新处理")
        return row

    @staticmethod
    def _legacy_auto_title(db: sqlite3.Connection, row: sqlite3.Row) -> bool:
        """旧版未记录标题来源，仅替换可从旧结构复现且未经编辑的自动标题。"""
        if db.execute("SELECT 1 FROM audit_logs WHERE version_id=? AND action IN ('编辑元数据','核对并确认元数据')",
                      (row["id"],)).fetchone():
            return False
        heading = db.execute(
            """SELECT json_extract(data, '$.text') FROM document_blocks
               WHERE processing_id=? AND json_extract(data, '$.kind')='heading'
               AND json_extract(data, '$.text') NOT LIKE '第%' ORDER BY sequence LIMIT 1""",
            (row["processing_id"],),
        ).fetchone()
        original = heading[0] if heading else Path(row["original_name"] or "").stem
        return row["title"] == original

    @staticmethod
    def _apply_suggestions(db: sqlite3.Connection, row: sqlite3.Row, processing: str, result: Extraction) -> None:
        sources = MetadataSources.model_validate_json(row["metadata_sources"])
        previous = load_extraction(db, row["processing_id"])
        if row["status"] == "review" and (not previous or sources.confirmed_processing):
            return
        sources.processing_id = processing
        values = {}
        for field in FIELDS:
            suggestion = getattr(result, field)
            values[field] = row[field]
            if sources.sources.get(field) == "manual":
                continue
            if previous:
                # 重新解析仅替换仍与上次自动建议一致的值，避免覆盖人工维护和历史数据。
                old = getattr(previous, field)
                if field == "title" and field not in sources.sources and old.source == "missing":
                    if not DraftIngestion._legacy_auto_title(db, row):
                        continue
                elif old.value != row[field] or old.source != sources.sources.get(field):
                    continue
                if suggestion.source in {"missing", "default"}:
                    continue
            elif row[field]:
                sources.sources[field] = "manual"
                continue
            values[field] = suggestion.value
            sources.sources[field] = suggestion.source
        db.execute(
            """UPDATE document_versions SET title=?, department=?, effective_date=?, expiration_date=?, metadata_sources=?,
               metadata_revision=metadata_revision+1 WHERE id=?""",
            (values["title"], values["department"], values["effective_date"], values["expiration_date"],
             sources.model_dump_json(), row["id"]),
        )

    def process(self, task: KnowledgeTask) -> None:
        if task.version_id is None:
            raise ValueError("解析任务未关联文档")
        row = self._load_draft(task.version_id)
        result = None
        if task.kind == "rechunk":
            parsed = self._read_structure(task.version_id, task.payload["processing_id"])
        else:
            self.queue.stage(task.id, "解析原件")
            try:
                parsed = parse_structure(self.originals / row["storage_name"])
            except RuntimeError as exc:
                # 底层异常可能含存储路径，任务页面展示可操作的提示。
                raise ValueError(f"无法解析 {row['original_name']}，请检查文件是否损坏或缺少文字层") from exc
            self.queue.stage(task.id, "识别文档标题、发布部门和有效期")
            uploaded = datetime.fromisoformat(row["uploaded_at"] or row["created_at"])
            if uploaded.tzinfo:
                uploaded = uploaded.astimezone(ZoneInfo("Asia/Shanghai"))
            sources = MetadataSources.model_validate_json(row["metadata_sources"])
            manual_dates = {
                field: date.fromisoformat(row[field])
                for field in ("effective_date", "expiration_date")
                if row[field] and sources.sources.get(field) == "manual"
            }
            result = extract(parsed.blocks, row["original_name"] or "", uploaded.date(),
                             manual_expiration=manual_dates.get("expiration_date"),
                             manual_effective=manual_dates.get("effective_date"))
        self.queue.stage(task.id, "切块与覆盖检查")
        chars = sum(len(block.text) for block in parsed.blocks)
        processing_id = uuid4().hex
        maximum = config.kb_chunk_max_chars()
        chunks = split_blocks(parsed.blocks, config.kb_chunk_target_chars(), maximum, config.kb_chunk_overlap_chars())
        validate_coverage(parsed.blocks, chunks, maximum)
        self.queue.stage(task.id, "保存解析结果", len(chunks), len(chunks))
        with self.database.connection(write=True) as db:
            self.queue.check_cancel(db, task.id)
            changed = db.execute(
                """UPDATE document_versions SET
                   processing_id = CASE WHEN status IN ('draft', 'review') THEN ? ELSE processing_id END,
                   status = CASE WHEN status = 'draft' THEN 'review' ELSE status END
                   WHERE id = ? AND status = ? AND metadata_revision = ?""",
                (processing_id, task.version_id, row["status"], row["metadata_revision"]),
            )
            if not changed.rowcount:
                raise ValueError("文档处理期间已变更，请重新提交解析任务")
            db.execute(
                """INSERT INTO processing_revisions (id, version_id, created_at, pages, chars, warnings)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (processing_id, task.version_id, utc_now(), parsed.pages, chars,
                 json.dumps(parsed.warnings, ensure_ascii=False)),
            )
            if result is None:
                copy_extraction(db, task.payload["processing_id"], processing_id)
            else:
                save_extraction(db, processing_id, result)
                if row["status"] in {"draft", "review"}:
                    self._apply_suggestions(db, row, processing_id, result)
            db.executemany(
                "INSERT INTO document_blocks (processing_id, sequence, data) VALUES (?, ?, ?)",
                [(processing_id, n, json.dumps(asdict(block), ensure_ascii=False))
                 for n, block in enumerate(parsed.blocks)],
            )
            db.executemany(
                """INSERT INTO chunks (id, processing_id, sequence, section_path, page_start, page_end,
                   article_number, text, source_spans) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(build_chunk_id(processing_id, c.page_start, n), processing_id, n, c.section,
                  c.page_start, c.page_end, c.article, c.text,
                  json.dumps([asdict(span) for span in c.spans]))
                 for n, c in enumerate(chunks)],
            )
            self.queue.complete(db, task.id, f"生成 {len(chunks)} 个知识块，等待确认发布")

    def _read_structure(self, version_id: str, processing_id: str) -> ParsedDocument:
        with self.database.connection() as db:
            source = db.execute(
                "SELECT pages, warnings FROM processing_revisions WHERE id = ? AND version_id = ?",
                (processing_id, version_id),
            ).fetchone()
            blocks = [
                Block(**json.loads(row["data"]))
                for row in db.execute("SELECT data FROM document_blocks WHERE processing_id = ? ORDER BY sequence",
                                      (processing_id,))
            ]
        if source is None or not blocks:
            raise ValueError("此处理版本没有结构化原文，请先重新解析")
        return ParsedDocument(blocks, source["pages"], json.loads(source["warnings"]))
