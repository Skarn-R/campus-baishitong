"""文档版本状态转换。调用方在同一写事务内准备和提交变更。"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

from kb.metadata.models import FIELDS, Extraction, MetadataSources, Validation, date_issues
from kb.metadata.storage import load_extraction
from kb.tasks import utc_now


def business_date() -> date:
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def version(db: sqlite3.Connection, version_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM document_versions WHERE id = ?", (version_id,)).fetchone()
    if row is None:
        raise KeyError(version_id)
    return row


def record(db: sqlite3.Connection, version_id: str, action: str, notice: str | None = None) -> None:
    db.execute("INSERT INTO audit_logs (version_id, action, created_at) VALUES (?, ?, ?)",
               (version_id, action, utc_now()))
    if notice:
        db.execute("INSERT INTO knowledge_events (id, version_id, kind) VALUES (?, ?, ?)",
                   (uuid4().hex, version_id, notice))


def edit_metadata(
    db: sqlite3.Connection, current: sqlite3.Row, changes: dict[str, object], confirmed: str | None,
) -> None:
    """合并部分字段，确认仅对当前选定的处理版本生效。"""
    values = dict(current)
    values["audience"] = json.loads(current["audience"])
    values.update(changes)
    values["department"] = (values["department"] or "").strip() or None
    values["title"] = (values["title"] or "").strip() or None
    if not values["title"] and "title" in changes:
        raise ValueError("文档标题不能为空")
    if current["status"] in {"disabled", "expired"} and not (values["department"] and values["effective_date"]):
        raise ValueError("历史版本需要部门和生效日期")
    start, end = values["effective_date"], values["expiration_date"]
    if end and start and end <= start:
        raise ValueError("失效日期须晚于生效日期")
    sources = MetadataSources.model_validate_json(current["metadata_sources"])
    for field in FIELDS:
        if values[field] != current[field]:
            sources.sources[field] = "manual"
            sources.confirmed_processing = None
    if confirmed:
        sources.confirmed_processing = confirmed
        selected = load_extraction(db, confirmed)
        if selected:
            sources.processing_id = confirmed
            for field in FIELDS:
                suggestion = getattr(selected, field)
                if values[field] == suggestion.value and suggestion.source != "missing":
                    sources.sources[field] = suggestion.source
    changed = db.execute(
        """UPDATE document_versions SET title=?, department=?, effective_date=?, expiration_date=?,
           source_url=?, audience=?, version_label=?, metadata_sources=?, metadata_revision=metadata_revision+1
           WHERE id=? AND metadata_revision=?""",
        (values["title"], values["department"], start, end, values["source_url"],
         json.dumps(values["audience"], ensure_ascii=False), values["version_label"],
         sources.model_dump_json(), current["id"], current["metadata_revision"]),
    )
    if not changed.rowcount:
        raise ValueError("文档版本已变更，请刷新后重试")
    record(db, current["id"], "核对并确认元数据" if confirmed else "编辑元数据")


def validate_metadata(
    row: sqlite3.Row | dict, processing_id: str | None, extraction: Extraction | None, today: date,
    confirmed: bool = False,
) -> Validation:
    effective = date.fromisoformat(row["effective_date"]) if row["effective_date"] else None
    expiration = date.fromisoformat(row["expiration_date"]) if row["expiration_date"] else None
    issues = date_issues(effective, expiration, today)
    if not row["title"] or not (row["department"] or "").strip() or (not effective and row["status"] != "active"):
        issues.append("发布需要标题、发布部门和生效日期")
    sources = MetadataSources.model_validate_json(row["metadata_sources"])
    # 重新解析仅提供建议。切换到与当前信息不一致的处理版本时必须重新核对。
    needs_review = False
    if extraction:
        needs_review = extraction.requires_confirmation or any(
            suggestion.source in {"extracted", "derived", "publication"} and suggestion.value != row[field]
            for field, suggestion in (("department", extraction.department),
                                      ("effective_date", extraction.effective_date),
                                      ("expiration_date", extraction.expiration_date))
        )
    pending = needs_review and sources.confirmed_processing != processing_id and not confirmed
    eligible = not issues and row["status"] in {"review", "active", "disabled", "expired", "superseded"}
    if pending:
        issues.append("请核对并确认所选处理版本的元数据")
    return Validation(is_expired=bool(expiration and expiration <= today), requires_confirmation=pending,
                      can_publish=eligible and not pending, can_publish_after_confirmation=eligible,
                      issues=issues)


def check_publication(
    db: sqlite3.Connection, version_id: str, processing_id: str, expected_revision: int,
    replaces: str | None, today: date, confirmed: bool = False,
) -> sqlite3.Row:
    row = version(db, version_id)
    if row["metadata_revision"] != expected_revision:
        raise ValueError("文档已被修改，请刷新后重新确认")
    if row["status"] not in {"review", "disabled", "superseded", "expired", "active"}:
        raise ValueError("此状态不能发布")
    if row["status"] == "active" and replaces:
        raise ValueError("现行版本仅可切换处理版本")
    if not db.execute(
        """SELECT 1 FROM processing_revisions p JOIN chunks c ON c.processing_id = p.id
           WHERE p.id = ? AND p.version_id = ? LIMIT 1""", (processing_id, version_id),
    ).fetchone():
        raise ValueError("所选处理版本不存在或没有可发布内容")
    validation = validate_metadata(row, processing_id, load_extraction(db, processing_id), today, confirmed)
    if not validation.can_publish:
        raise ValueError("，".join(validation.issues))
    return row


def publish(
    db: sqlite3.Connection, version_id: str, processing_id: str, expected_revision: int,
    replaces: str | None, today: date, confirmed: bool = False,
) -> None:
    row = check_publication(db, version_id, processing_id, expected_revision, replaces, today, confirmed)
    replacing_processing = row["status"] == "active" and replaces is None
    effective = date.fromisoformat(row["effective_date"]) if row["effective_date"] else today

    group = row["document_id"]
    if replaces:
        other = version(db, replaces)
        if other["id"] == version_id or other["status"] != "active":
            raise ValueError("只能明确替代另一份当前生效的文档")
        if effective < date.fromisoformat(other["effective_date"] or "0001-01-01"):
            raise ValueError("新版本生效日期早于待替代版本")
        if group != other["document_id"] and db.execute(
            "SELECT 1 FROM document_versions WHERE document_id = ? AND id != ?", (group, version_id),
        ).fetchone():
            raise ValueError("已有版本关系的文档不能移动到另一组")
        group = other["document_id"]
    active = db.execute(
        "SELECT id FROM document_versions WHERE document_id = ? AND status = 'active' AND id != ?",
        (group, version_id),
    ).fetchone()
    if active and active["id"] != replaces:
        raise ValueError("存在生效版本，请明确确认替代关系")
    if not replacing_processing and db.execute(
        "SELECT 1 FROM document_versions WHERE document_id = ? AND status = 'scheduled' AND id != ?",
        (group, version_id),
    ).fetchone():
        raise ValueError("已有一个待生效版本")

    if effective > today:
        if row["status"] == "active":
            raise ValueError("现行版本不能改为待生效")
        state = "scheduled"
    else:
        state = "active"
        if replaces:
            _supersede(db, replaces, version_id)
    db.execute(
        """UPDATE document_versions SET document_id = ?, status = ?, processing_id = ?, supersedes_id = ?,
           superseded_by = NULL, published_at = ?, metadata_revision = metadata_revision + 1 WHERE id = ?""",
        (group, state, processing_id, replaces or row["supersedes_id"],
         (row["published_at"] or utc_now()) if replacing_processing else utc_now(), version_id),
    )
    if state == "active":
        db.execute("UPDATE processing_revisions SET published_at = COALESCE(published_at, ?) WHERE id = ?",
                   (utc_now(), processing_id))
    if group != row["document_id"]:
        db.execute("DELETE FROM documents WHERE id = ?", (row["document_id"],))
    if confirmed:
        sources = MetadataSources.model_validate_json(row["metadata_sources"])
        sources.confirmed_processing = processing_id
        db.execute("UPDATE document_versions SET metadata_sources=? WHERE id=?",
                   (sources.model_dump_json(), version_id))
        record(db, version_id, "确认处理版本元数据")
    action = "切换处理版本" if replacing_processing else ("安排生效" if state == "scheduled" else "发布")
    record(db, version_id, action,
           ("版本更新" if replaces else "新文档发布") if state == "active" and row["status"] != "active" else None)


def _supersede(db: sqlite3.Connection, old: str, new: str) -> None:
    db.execute(
        """UPDATE document_versions SET status = 'superseded', superseded_by = ?,
           metadata_revision = metadata_revision + 1 WHERE id = ? AND status = 'active'""", (new, old),
    )


def switch_due(db: sqlite3.Connection, today: date) -> bool:
    day = today.isoformat()
    due = db.execute(
        """SELECT id, supersedes_id, expiration_date, processing_id FROM document_versions
           WHERE status = 'scheduled' AND effective_date <= ? ORDER BY effective_date, id""", (day,),
    ).fetchall()
    expired = db.execute(
        "SELECT id FROM document_versions WHERE status = 'active' AND expiration_date <= ?", (day,),
    ).fetchall()
    for row in due:
        version_id = row["id"]
        state = "expired" if row["expiration_date"] and row["expiration_date"] <= day else "active"
        if state == "active" and row["supersedes_id"]:
            _supersede(db, row["supersedes_id"], version_id)
        db.execute(
            """UPDATE document_versions SET status = ?, metadata_revision = metadata_revision + 1
               WHERE id = ?""", (state, version_id),
        )
        notice = ("版本更新" if row["supersedes_id"] else "新文档发布") if state == "active" else None
        if state == "active":
            db.execute("UPDATE processing_revisions SET published_at = COALESCE(published_at, ?) WHERE id = ?",
                       (utc_now(), row["processing_id"]))
        record(db, version_id, "到期生效" if state == "active" else "已过期", notice)
    for row in expired:
        changed = db.execute(
            """UPDATE document_versions SET status = 'expired', metadata_revision = metadata_revision + 1
               WHERE id = ? AND status = 'active'""", (row["id"],),
        )
        if changed.rowcount:
            record(db, row["id"], "已过期", "文档失效")
    return bool(due or expired)


def withdraw(db: sqlite3.Connection, version_id: str, target: str) -> None:
    row = version(db, version_id)
    if row["status"] == target:
        return
    if target not in {"disabled", "trash"} or row["status"] in {"trash", "purging", "purged"}:
        raise ValueError("当前文档状态不允许此操作")
    if target == "disabled" and row["status"] not in {"active", "scheduled"}:
        raise ValueError("仅能禁用生效或待生效的版本")
    db.execute(
        """UPDATE document_versions SET status = ?, restore_from = ?, deleted_at = ?,
           metadata_revision = metadata_revision + 1 WHERE id = ?""",
        (target, row["status"], utc_now() if target == "trash" else None, version_id),
    )
    notice = "撤下关联通知" if target == "trash" else ("文档失效" if row["status"] == "active" else None)
    record(db, version_id, "移入回收站" if target == "trash" else "禁用", notice)


def restore(db: sqlite3.Connection, version_id: str) -> str:
    row = version(db, version_id)
    if row["status"] != "trash":
        raise ValueError("仅能恢复回收站中的版本")
    prior = row["restore_from"]
    state = prior if prior in {"draft", "review", "superseded", "expired"} else "disabled"
    db.execute(
        """UPDATE document_versions SET status = ?, deleted_at = NULL, restore_from = NULL,
           metadata_revision = metadata_revision + 1 WHERE id = ?""", (state, version_id),
    )
    record(db, version_id, "恢复")
    return state
