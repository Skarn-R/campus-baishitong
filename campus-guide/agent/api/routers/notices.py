# -*- coding: utf-8 -*-
"""通知接口：对外列表与管理端增删改。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from agent.api.common import doc_title_of
from agent.api.models import (
    NoticeCreateRequest,
    NoticeDeleteResponse,
    NoticeInfo,
    NoticeListResponse,
    NoticeUpdateRequest,
)
from agent.api.security import require_admin
from kb import notices as notices_store

router = APIRouter(tags=["通知"])


@router.get(
    "/api/notices",
    response_model=NoticeListResponse,
    summary="通知列表（对外）",
)
def list_public_notices(category: str | None = None, limit: int = 20) -> NoticeListResponse:
    """返回上线且未过期的通知：置顶在前，其次按发布时间从新到旧。"""
    items = notices_store.list_notices(category=category, limit=max(1, min(limit, 100)))
    return NoticeListResponse(notices=[NoticeInfo(**item) for item in items])


@router.get(
    "/api/admin/notices",
    response_model=NoticeListResponse,
    summary="通知列表（管理端）",
    dependencies=[Depends(require_admin)],
)
def list_admin_notices() -> NoticeListResponse:
    """返回全部通知，含已下线与已过期。"""
    items = notices_store.list_notices(include_hidden=True)
    return NoticeListResponse(notices=[NoticeInfo(**item) for item in items])


@router.post(
    "/api/admin/notices",
    response_model=NoticeInfo,
    summary="发布通知",
    dependencies=[Depends(require_admin)],
)
def create_notice(req: NoticeCreateRequest) -> NoticeInfo:
    """管理员手动发布一条通知。"""
    doc_title = doc_title_of(req.doc_id)
    try:
        item = notices_store.create_notice(
            title=req.title,
            content=req.content,
            dept=req.dept,
            category=req.category,
            pinned=req.pinned,
            expires_at=req.expires_at,
            doc_id=req.doc_id,
            doc_title=doc_title,
            link=req.link,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return NoticeInfo(**item)


@router.put(
    "/api/admin/notices/{notice_id}",
    response_model=NoticeInfo,
    summary="编辑或下线通知",
    dependencies=[Depends(require_admin)],
)
def update_notice(notice_id: str, req: NoticeUpdateRequest) -> NoticeInfo:
    """修改通知字段；status 传“已下线”即下线，传“上线”即重新上线。"""
    fields = req.model_dump(exclude_none=True)
    if "doc_id" in fields:
        fields["doc_title"] = doc_title_of(fields["doc_id"])
    try:
        item = notices_store.update_notice(notice_id, **fields)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="通知不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return NoticeInfo(**item)


@router.delete(
    "/api/admin/notices/{notice_id}",
    response_model=NoticeDeleteResponse,
    summary="删除通知",
    dependencies=[Depends(require_admin)],
)
def delete_notice(notice_id: str) -> NoticeDeleteResponse:
    """永久删除一条通知。"""
    try:
        notices_store.delete_notice(notice_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="通知不存在") from exc
    return NoticeDeleteResponse(ok=True, notice_id=notice_id)
