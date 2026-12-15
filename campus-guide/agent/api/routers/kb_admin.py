"""知识库管理员接口。"""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from agent.api.common import knowledge_service
from agent.api.models import BatchConfirmation, BatchSelection
from agent.knowledge import publication
from agent.api.models import DocumentEdit, JobReceipt, Publication, RechunkRequest, UploadReceipt
from agent.api.security import require_admin
from agent.knowledge.indexing import get_setting
from agent.knowledge.ingestion import DraftMetadata
from kb.files import FileSizeError
from kb.metadata.storage import load_extraction
from kb.repositories import STATUS_LABELS, list_versions, processing_chunks
from kb.versions import business_date, edit_metadata, validate_metadata, version

router = APIRouter(prefix="/api/admin/kb", tags=["知识库管理"], dependencies=[Depends(require_admin)])
PageSize = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def submit_upload(
    file: UploadFile, dept: str, effective_date: date | None, title: str | None,
    audience: str | None, source_url: str | None, expiration_date: date | None,
) -> UploadReceipt:
    try:
        metadata = DraftMetadata(
            dept.strip(), effective_date, (title or "").strip() or None,
            tuple(value.strip() for value in (audience or "").replace("，", ",").replace("、", ",").split(",")
                  if value.strip()),
            (source_url or "").strip() or None, expiration_date,
        )
        item = knowledge_service().submit(file.filename or "", file.file, metadata)
    except FileSizeError as exc:
        raise HTTPException(413, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return UploadReceipt(task_id=item.task_id, version_id=item.version_id, duplicate=item.duplicate)


@router.post("/documents", status_code=202)
def upload(
    file: UploadFile = File(...), dept: str = Form(""), effective_date: date | None = Form(None),
    title: str | None = Form(None), audience: str | None = Form(None), source_url: str | None = Form(None),
    expiration_date: date | None = Form(None),
) -> UploadReceipt:
    return submit_upload(file, dept, effective_date, title, audience, source_url, expiration_date)


@router.get("/documents")
def documents(query: str = "", status: str | None = None, limit: PageSize = 30, offset: Offset = 0) -> dict[str, Any]:
    if status and status not in STATUS_LABELS:
        raise HTTPException(400, "未知的文档状态")
    with knowledge_service().database.connection() as db:
        total, rows = list_versions(db, status=status, query=query.strip(), limit=limit, offset=offset)
        today = business_date()
        for row in rows:
            processing = row["processing_id"]
            validation = validate_metadata(row, processing, load_extraction(db, processing), today)
            row["metadata_validation"] = validation.model_dump()
            row["metadata_sources"] = json.loads(row["metadata_sources"])
    return {"documents": rows, "total": total}


@router.get("/overview")
def overview() -> dict[str, Any]:
    return knowledge_service().overview()


def _version(db: sqlite3.Connection, doc_id: str) -> sqlite3.Row:
    try:
        return version(db, doc_id)
    except KeyError as exc:
        raise HTTPException(404, "文档不存在") from exc


@router.get("/documents/{doc_id}")
def detail(doc_id: str, processing: str | None = None) -> dict[str, Any]:
    with knowledge_service().database.connection() as db:
        current = _version(db, doc_id)
        selected = _resolve_processing(db, doc_id, processing) if processing else current["processing_id"]
        extraction = load_extraction(db, selected)
        validation = validate_metadata(current, selected, extraction, business_date())
        row = dict(current)
        row["metadata_sources"] = json.loads(row["metadata_sources"])
        row["audience"] = json.loads(row["audience"])
        revisions = [dict(item) for item in db.execute(
            """SELECT id, pages, chars, warnings, created_at FROM processing_revisions
               WHERE version_id = ? ORDER BY created_at DESC""", (doc_id,),
        )]
        for revision in revisions:
            revision["warnings"] = json.loads(revision["warnings"])
        history = [dict(item) for item in db.execute(
            """SELECT id, title, status, effective_date, version_label FROM document_versions
               WHERE document_id = ? ORDER BY effective_date DESC""", (row["document_id"],),
        )]
        audit = [dict(item) for item in db.execute(
            "SELECT action, created_at FROM audit_logs WHERE version_id = ? ORDER BY id DESC LIMIT 100", (doc_id,),
        )]
    return {"document": row, "processing": revisions, "versions": history, "audit": audit,
            "metadata_extraction": extraction, "metadata_validation": validation}


@router.patch("/documents/{doc_id}")
def edit(doc_id: str, request: DocumentEdit) -> dict[str, bool]:
    with knowledge_service().database.connection(write=True) as db:
        current = _version(db, doc_id)
        if current["metadata_revision"] != request.revision or current["status"] not in {
            "draft", "review", "disabled", "expired",
        }:
            raise HTTPException(409, "文档已更新或当前状态不允许编辑")
        if request.confirm_processing:
            _resolve_processing(db, doc_id, request.confirm_processing)
        changes = request.model_dump(mode="json", exclude_unset=True, exclude={"revision", "confirm_processing"})
        try:
            if "source_url" in changes:
                DraftMetadata(source_url=changes["source_url"])
            edit_metadata(db, current, changes, request.confirm_processing)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    return {"ok": True}


@router.get("/documents/{doc_id}/file")
def original(doc_id: str) -> FileResponse:
    service = knowledge_service()
    with service.database.connection() as db:
        row = _version(db, doc_id)
        file = db.execute("SELECT storage_name FROM document_files WHERE id=?", (row["file_id"],)).fetchone()
        if file is None or row["status"] in {"purging", "purged"}:
            raise HTTPException(404, "原件不可用")
        path = service.originals / file["storage_name"]
    if not path.is_file():
        raise HTTPException(404, "原件不存在")
    return FileResponse(path, filename=row["original_name"], media_type="application/octet-stream",
                        headers={"X-Content-Type-Options": "nosniff"})


def _resolve_processing(db: sqlite3.Connection, doc_id: str, processing: str | None) -> str:
    chosen = processing or _version(db, doc_id)["processing_id"]
    if not db.execute("SELECT 1 FROM processing_revisions WHERE id=? AND version_id=?", (chosen, doc_id)).fetchone():
        raise HTTPException(404, "处理版本不存在")
    return chosen


@router.get("/documents/{doc_id}/blocks")
def blocks(doc_id: str, processing: str | None = None, limit: PageSize = 30, offset: Offset = 0) -> dict[str, Any]:
    with knowledge_service().database.connection() as db:
        key = _resolve_processing(db, doc_id, processing)
        rows = [json.loads(row["data"]) for row in db.execute(
            "SELECT data FROM document_blocks WHERE processing_id=? ORDER BY sequence LIMIT ? OFFSET ?",
            (key, limit, offset),
        )]
    return {"blocks": rows}


@router.get("/documents/{doc_id}/chunks")
def chunks(doc_id: str, processing: str | None = None, limit: PageSize = 30, offset: Offset = 0) -> dict[str, Any]:
    with knowledge_service().database.connection() as db:
        key = _resolve_processing(db, doc_id, processing)
        rows = processing_chunks(db, doc_id, key)
    return {"chunks": rows[offset:offset + limit], "total": len(rows)}


def submit_job(kind: str, doc_id: str | None, payload: dict[str, Any]) -> JobReceipt:
    try:
        return JobReceipt(task_id=knowledge_service().submit_job(kind, doc_id, payload))
    except KeyError as exc:
        raise HTTPException(404, "文档不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/publication-batches/preview")
def batch_preview(selection: BatchSelection) -> dict[str, Any]:
    with knowledge_service().database.connection(write=True) as db:
        try:
            key = publication.preview(db, **selection.model_dump())
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return publication.report(db, key)


@router.post("/publication-batches/{batch_id}/submit", status_code=202)
def batch_submit(batch_id: str, body: BatchConfirmation) -> dict[str, Any]:
    if not body.confirm:
        raise HTTPException(422, "请先核对并确认批量发布")
    service = knowledge_service()
    with service.database.connection(write=True) as db:
        try:
            publication.submit(db, batch_id)
        except KeyError as exc:
            raise HTTPException(404, "批次不存在") from exc
        result = publication.report(db, batch_id)
    service.worker.wake()
    return result


@router.get("/publication-batches")
def batches(limit: PageSize = 20, offset: Offset = 0) -> dict[str, Any]:
    with knowledge_service().database.connection() as db:
        rows = db.execute("SELECT id FROM publication_batches WHERE submitted_at IS NOT NULL "
                          "ORDER BY submitted_at DESC, rowid DESC LIMIT ? OFFSET ?", (limit, offset))
        return {"batches": [publication.report(db, row["id"], details=False) for row in rows]}


@router.get("/publication-batches/{batch_id}")
def batch_detail(batch_id: str) -> dict[str, Any]:
    with knowledge_service().database.connection() as db:
        try:
            return publication.report(db, batch_id)
        except KeyError as exc:
            raise HTTPException(404, "批次不存在") from exc


@router.post("/documents/{doc_id}/publish", status_code=202)
def publish(doc_id: str, request: Publication) -> JobReceipt:
    return submit_job("publish", doc_id, request.model_dump())


@router.post("/documents/{doc_id}/reparse", status_code=202)
def reparse(doc_id: str) -> JobReceipt:
    return submit_job("parse", doc_id, {})


@router.post("/documents/{doc_id}/rechunk", status_code=202)
def rechunk(doc_id: str, request: RechunkRequest) -> JobReceipt:
    return submit_job("rechunk", doc_id, request.model_dump())


def change_status(doc_id: str, target: str) -> dict[str, bool]:
    try:
        knowledge_service().set_status(doc_id, target)
    except KeyError as exc:
        raise HTTPException(404, "文档不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/documents/{doc_id}/disable")
def disable(doc_id: str) -> dict[str, bool]:
    return change_status(doc_id, "disabled")


@router.delete("/documents/{doc_id}")
def trash(doc_id: str) -> dict[str, bool]:
    return change_status(doc_id, "trash")


@router.post("/trash/{doc_id}/restore")
def restore(doc_id: str) -> dict[str, bool]:
    return change_status(doc_id, "restore")


@router.delete("/trash/{doc_id}/purge", status_code=202)
def purge(doc_id: str, confirm: str = Query(...)) -> JobReceipt:
    if confirm != doc_id:
        raise HTTPException(422, "确认标识与待删除文档不一致")
    return submit_job("purge", doc_id, {})


@router.get("/tasks")
def tasks(limit: PageSize = 50, offset: Offset = 0) -> dict[str, Any]:
    return {"tasks": [_task_view(row) for row in knowledge_service().queue.list(limit, offset)]}


def _task_view(row: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key != "payload"}


@router.get("/tasks/{task_id}")
def task(task_id: str) -> dict[str, Any]:
    try:
        return _task_view(knowledge_service().queue.get(task_id))
    except KeyError as exc:
        raise HTTPException(404, "任务不存在") from exc


def _task_action(task_id: str, retry: bool) -> dict[str, bool]:
    service = knowledge_service()
    try:
        (service.queue.retry if retry else service.queue.cancel)(task_id)
    except KeyError as exc:
        raise HTTPException(404, "任务不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    service.worker.wake()
    return {"ok": True}


@router.post("/tasks/{task_id}/retry")
def retry(task_id: str) -> dict[str, bool]:
    return _task_action(task_id, True)


@router.post("/tasks/{task_id}/cancel")
def cancel(task_id: str) -> dict[str, bool]:
    return _task_action(task_id, False)


@router.get("/indexes/status")
def indexes() -> dict[str, Any]:
    service = knowledge_service()
    with service.database.connection() as db:
        name = get_setting(db, "active_index")
        entries = [dict(row) for row in db.execute(
            "SELECT * FROM index_generations ORDER BY created_at DESC LIMIT 20"
        )]
        try:
            available = service.index.collection(db) is not None
        except Exception:
            available = False
    return {"active": name, "configured": service.index.fingerprint, "generations": entries, "available": available}


@router.post("/indexes/rebuild", status_code=202)
def rebuild(mode: Annotated[str, Query(pattern="^(full|incremental)$")] = "full") -> JobReceipt:
    return submit_job("index", None, {"mode": mode})


@router.post("/indexes/check", status_code=202)
def check_indexes() -> JobReceipt:
    return submit_job("check", None, {})
