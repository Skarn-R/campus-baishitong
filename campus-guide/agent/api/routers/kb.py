# -*- coding: utf-8 -*-
"""知识库管理接口：文档列表、上传、全量入库、切块预览、禁用、入库任务。"""
from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from agent.api.common import (
    DATA_DIR,
    create_task,
    load_docs,
    reload_state,
    run_ingest_task,
    task_list,
)
from agent.api.models import (
    DisableResponse,
    DocChunk,
    DocChunksResponse,
    DocInfo,
    DocsResponse,
    IngestRequest,
    IngestResponse,
    TaskInfo,
    TaskListResponse,
    UploadResponse,
)
from agent.api.security import require_admin
from kb import manage
from kb.build_all import build_knowledge_base

router = APIRouter(tags=["知识库"])


@router.post(
    "/api/upload",
    response_model=UploadResponse,
    summary="上传文档",
    dependencies=[Depends(require_admin)],
)
def upload(
    file: UploadFile = File(...),
    dept: str = Form(...),
    effective_date: str = Form(...),
    title: str | None = Form(default=None),
    audience: str | None = Form(default=None),
    source_url: str | None = Form(default=None),
) -> UploadResponse:
    """保存上传文件并创建后台入库任务。"""
    if not dept.strip():
        raise HTTPException(status_code=400, detail="dept 不能为空")
    if not effective_date.strip():
        raise HTTPException(status_code=400, detail="effective_date 不能为空")
    try:
        datetime.strptime(effective_date.strip(), "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="effective_date 需为 YYYY-MM-DD") from exc
    name = file.filename or "upload.bin"
    if Path(name).suffix.lower() not in (".pdf", ".docx", ".txt", ".md"):
        raise HTTPException(status_code=400, detail="仅支持 pdf/docx/txt/md")
    data = file.file.read()
    max_size = 20 * 1024 * 1024  # 20 MB
    if len(data) > max_size:
        raise HTTPException(status_code=413, detail=f"文件超过 {max_size // 1024 // 1024} MB 限制")
    if not data:
        raise HTTPException(status_code=400, detail="文件是空的")
    path = manage.save_upload(name, data)
    meta = {
        "original_file": name,
        "dept": dept.strip(),
        "effective_date": effective_date.strip(),
        "title": (title or "").strip() or None,
        "audience": audience,
        "source_url": (source_url or "").strip() or None,
    }
    task_id = create_task(path.name, meta["title"] or path.stem)
    threading.Thread(target=run_ingest_task, args=(task_id, path, meta), daemon=True).start()
    return UploadResponse(ok=True, task_id=task_id)


@router.post(
    "/api/ingest",
    response_model=IngestResponse,
    summary="重新入库",
    dependencies=[Depends(require_admin)],
)
def ingest(req: IngestRequest) -> IngestResponse:
    """扫描原始目录并重建知识库。"""
    result = build_knowledge_base(
        raw_dir=DATA_DIR / "raw",
        parsed_dir=DATA_DIR / "parsed",
        chunks_path=DATA_DIR / "chunks.jsonl",
        mode=req.mode,
        dry_run=req.dry_run,
    )
    if not req.dry_run:
        reload_state()
    return IngestResponse(
        ok=True,
        docs=int(result["docs"]),
        chunks=int(result["chunks"]),
    )


@router.get(
    "/api/docs",
    response_model=DocsResponse,
    summary="文档列表",
)
def docs() -> DocsResponse:
    """返回知识库文档清单。"""
    meta = load_docs()
    doc_infos = [
        DocInfo(
            doc_id=doc.get("doc_id", ""),
            title=doc.get("title", ""),
            file=doc.get("file", ""),
            dept=doc.get("dept"),
            pages=doc.get("pages"),
            chunks=int(doc.get("chunks", 0)),
            effective_date=doc.get("effective_date"),
            status=doc.get("status", "有效"),
            original_file=doc.get("original_file"),
            audience=doc.get("audience", []),
            superseded_by=doc.get("superseded_by"),
            uploaded_at=doc.get("uploaded_at"),
        )
        for doc in meta.get("docs", [])
    ]
    return DocsResponse(
        docs=doc_infos,
        chunks=int(meta.get("chunks", 0)),
        built_at=meta.get("built_at"),
        errors=meta.get("errors", []),
    )


@router.get(
    "/api/admin/tasks",
    response_model=TaskListResponse,
    summary="入库任务列表",
    dependencies=[Depends(require_admin)],
)
def admin_tasks() -> TaskListResponse:
    """返回最近的入库任务。"""
    return TaskListResponse(tasks=[TaskInfo(**task) for task in task_list()])


@router.get(
    "/api/admin/tasks/{task_id}",
    response_model=TaskInfo,
    summary="入库任务详情",
    dependencies=[Depends(require_admin)],
)
def admin_task(task_id: str) -> TaskInfo:
    """返回单个入库任务。"""
    for task in task_list():
        if task["task_id"] == task_id:
            return TaskInfo(**task)
    raise HTTPException(status_code=404, detail="任务不存在")


@router.get(
    "/api/docs/{doc_id}/chunks",
    response_model=DocChunksResponse,
    summary="文档切块预览",
    dependencies=[Depends(require_admin)],
)
def doc_chunks(doc_id: str) -> DocChunksResponse:
    """返回指定文档的全部知识块。"""
    if not any(doc.get("doc_id") == doc_id for doc in load_docs().get("docs", [])):
        raise HTTPException(status_code=404, detail="文档不存在")
    chunks = manage.get_doc_chunks(doc_id)
    return DocChunksResponse(
        doc_id=doc_id,
        chunks=[
            DocChunk(
                chunk_id=chunk["chunk_id"],
                page=chunk.get("page"),
                section_path=chunk.get("section_path", ""),
                text=chunk.get("text", ""),
                status=chunk.get("status", "有效"),
            )
            for chunk in chunks
        ],
    )


@router.post(
    "/api/docs/{doc_id}/disable",
    response_model=DisableResponse,
    summary="禁用文档",
    dependencies=[Depends(require_admin)],
)
def disable_doc(doc_id: str) -> DisableResponse:
    """把文档标为已失效并从检索中排除。"""
    try:
        manage.disable_document(doc_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="文档不存在") from exc
    reload_state()
    return DisableResponse(ok=True, doc_id=doc_id)

