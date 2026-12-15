# -*- coding: utf-8 -*-
"""公开文档与历史引用。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from agent.api.common import knowledge_service
from agent.api.models import DocInfo, DocsResponse, HistoricalCitation
from kb.repositories import historical_citation

router = APIRouter(tags=["知识库"])


@router.get("/api/citations/{chunk_id}", response_model=HistoricalCitation, response_model_exclude_none=True)
def citation(chunk_id: str) -> HistoricalCitation:
    with knowledge_service().database.connection() as db:
        found = historical_citation(db, chunk_id)
    if not found:
        raise HTTPException(404, "出处不可查看")
    return HistoricalCitation(**found)


@router.get(
    "/api/docs",
    response_model=DocsResponse,
    summary="文档列表",
)
def docs() -> DocsResponse:
    """返回知识库文档清单。"""
    meta = knowledge_service().public_manifest()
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
