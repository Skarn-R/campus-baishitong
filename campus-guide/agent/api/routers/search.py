# -*- coding: utf-8 -*-
"""检索接口：`POST /api/search`。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

import config
from agent.api.common import get_state
from agent.api.models import SearchChunk, SearchRequest, SearchResponse

router = APIRouter(tags=["检索"])


@router.post(
    "/api/search",
    response_model=SearchResponse,
    response_model_exclude_unset=True,
    summary="混合检索",
)
def search(req: SearchRequest) -> SearchResponse:
    """执行向量与 BM25 双路召回、RRF 融合与重排。"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")
    top_k = req.top_k or config.top_k()
    filters = req.filters.model_dump() if req.filters else None
    hits = get_state()["service"].search(req.query, top_k=top_k, filters=filters)
    chunks = [
        SearchChunk(
            chunk_id=hit["chunk_id"],
            doc_id=hit.get("doc_id", ""),
            text=hit["text"],
            doc_title=hit["doc_title"],
            section_path=hit["section_path"],
            page=hit["page"],
            score=hit["score"],
            source_url=hit["source_url"],
            **{key: hit[key] for key in ("page_end", "article_number", "version_label", "effective_date")
               if hit.get(key) is not None},
        )
        for hit in hits
    ]
    return SearchResponse(chunks=chunks)
