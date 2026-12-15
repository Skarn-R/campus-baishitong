"""从同一数据库读取管理数据、历史引用和正式检索语料。"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from kb.versions import business_date

STATUS_LABELS = {
    "draft": "草稿", "review": "待发布", "scheduled": "待生效", "active": "有效",
    "superseded": "已被替代", "disabled": "已失效", "expired": "已过期",
    "trash": "回收站", "purging": "正在清理", "purged": "已彻底删除",
}

# 后台尚未补执行切换时，仍须停止提供已经到期或被正式替代的旧制度。
_VISIBLE = """
    v.status = 'active' AND (v.expiration_date IS NULL OR v.expiration_date > :day)
    AND NOT EXISTS (
        SELECT 1 FROM document_versions next WHERE next.supersedes_id = v.id
        AND next.status = 'scheduled' AND next.effective_date <= :day
        AND (next.expiration_date IS NULL OR next.expiration_date > :day)
    )
"""
# 公开文档、知识块和发布通知共用同一日期口径，临时管理日期不能作为制度事实。
PUBLIC_EFFECTIVE_DATE = """
    CASE WHEN json_extract(v.metadata_sources, '$.sources.effective_date') IN ('default','adjusted','publication')
         THEN NULL ELSE v.effective_date END
"""
_CHUNKS = f"""
    SELECT c.id AS chunk_id, v.id AS doc_id, c.text, c.section_path,
           c.page_start AS page, c.page_end, c.article_number, c.source_spans,
           v.title AS doc_title, v.department AS dept,
           {PUBLIC_EFFECTIVE_DATE} AS effective_date,
           v.version_label, v.audience, v.source_url, v.status, c.processing_id
    FROM chunks c JOIN processing_revisions p ON p.id = c.processing_id
    JOIN document_versions v ON v.id = p.version_id
"""


def _chunk(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["status"] = STATUS_LABELS[row["status"]]
    result["audience"] = json.loads(row["audience"])
    result["source_spans"] = json.loads(row["source_spans"])
    return result


def public_chunks(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_chunk(row) for row in db.execute(
        _CHUNKS + f" WHERE c.processing_id = v.processing_id AND {_VISIBLE} ORDER BY v.id, c.sequence",
        {"day": business_date().isoformat()},
    )]


def indexable_chunks(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_chunk(row) for row in db.execute(
        _CHUNKS + """ WHERE c.processing_id = v.processing_id AND v.status IN ('active', 'scheduled')
                       ORDER BY v.id, c.sequence"""
    )]


def processing_chunks(db: sqlite3.Connection, version_id: str, processing: str) -> list[dict[str, Any]]:
    return [_chunk(row) for row in db.execute(
        _CHUNKS + " WHERE v.id = ? AND c.processing_id = ? ORDER BY c.sequence", (version_id, processing)
    )]


def live_ids(db: sqlite3.Connection, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    return {row["id"] for row in db.execute(
        f"""SELECT c.id FROM chunks c JOIN document_versions v ON v.processing_id = c.processing_id
            WHERE c.id IN (SELECT value FROM json_each(:ids)) AND {_VISIBLE}""",
        {"ids": json.dumps(ids), "day": business_date().isoformat()},
    )}


def historical_citation(db: sqlite3.Connection, chunk_id: str) -> dict[str, Any] | None:
    row = db.execute(_CHUNKS + """ WHERE c.id = ? AND p.published_at IS NOT NULL
                     AND v.status NOT IN ('draft','review','scheduled','trash','purging','purged')""",
                     (chunk_id,)).fetchone()
    if row:
        item = _chunk(row)
        return {"doc_id": item["doc_id"], "chunk_id": chunk_id, "doc_title": item["doc_title"],
                "snippet": item["text"], "section_path": item["section_path"], "page": item["page"],
                "page_end": item["page_end"], "article_number": item["article_number"],
                "source_status": ("历史依据" if row["status"] == "active" and not live_ids(db, [chunk_id])
                                  else item["status"])}
    deleted = db.execute("SELECT version_id FROM citation_tombstones WHERE chunk_id=?", (chunk_id,)).fetchone()
    if deleted:
        return {"doc_id": deleted["version_id"], "chunk_id": chunk_id, "source_status": "已彻底删除"}
    return None


def list_versions(
    db: sqlite3.Connection, *, public: bool = False, status: str | None = None,
    query: str = "", limit: int = 100, offset: int = 0,
) -> tuple[int, list[dict[str, Any]]]:
    params = {"day": business_date().isoformat(), "limit": limit, "offset": offset,
              "query": query, "status": status}
    condition = _VISIBLE if public else (
        "v.status = :status" if status else "v.status NOT IN ('trash','purging','purged')"
    )
    where = f""" WHERE ({condition}) AND (
        instr(COALESCE(v.title, ''), :query) > 0 OR instr(COALESCE(v.original_name, ''), :query) > 0
        OR instr(COALESCE(v.department, ''), :query) > 0)"""
    count = db.execute("SELECT COUNT(*) FROM document_versions v" + where, params).fetchone()[0]
    rows = db.execute(
        f"""SELECT v.*, p.pages, p.chars, {PUBLIC_EFFECTIVE_DATE} AS public_date,
                  (SELECT COUNT(*) FROM chunks c WHERE c.processing_id = v.processing_id) AS chunks
           FROM document_versions v LEFT JOIN processing_revisions p ON p.id = v.processing_id"""
        + where + " ORDER BY v.created_at DESC, v.id LIMIT :limit OFFSET :offset", params,
    )
    result = []
    for row in rows:
        entry = dict(row)
        public_date = entry.pop("public_date")
        if public:
            entry["effective_date"] = public_date
        entry["audience"] = json.loads(entry["audience"])
        result.append(entry)
    return count, result
