# -*- coding: utf-8 -*-
"""日志管理接口：文件列表、内容读取、单日删除与清空。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

import config
from agent.api.models import (
    LogContentResponse,
    LogDeleteResponse,
    LogEntry,
    LogFileInfo,
    LogListResponse,
)
from agent.api.security import require_admin
from agent.logging_setup import (
    clear_log_files,
    delete_log_file,
    list_log_files,
    log_dir,
    read_log_file,
)

router = APIRouter(tags=["日志"])


@router.get(
    "/api/admin/logs",
    response_model=LogListResponse,
    summary="日志文件列表",
    dependencies=[Depends(require_admin)],
)
def admin_logs() -> LogListResponse:
    """返回按日切分的日志文件与目录概况。"""
    files = list_log_files()
    return LogListResponse(
        directory=str(log_dir()),
        retention_days=config.log_retention_days(),
        total_size_bytes=sum(item["size_bytes"] for item in files),
        file_count=len(files),
        files=[LogFileInfo(**item) for item in files],
    )


@router.delete(
    "/api/admin/logs",
    response_model=LogDeleteResponse,
    summary="清空全部日志",
    dependencies=[Depends(require_admin)],
)
def admin_logs_clear() -> LogDeleteResponse:
    """删除全部日志文件。"""
    return LogDeleteResponse(ok=True, deleted=clear_log_files())


@router.get(
    "/api/admin/logs/{name}",
    response_model=LogContentResponse,
    summary="日志内容",
    dependencies=[Depends(require_admin)],
)
def admin_log_content(
    name: str,
    limit: int = 200,
    level: str | None = None,
    event: str | None = None,
    keyword: str | None = None,
) -> LogContentResponse:
    """读取日志文件最近 N 行，可按级别、事件、关键词筛选。"""
    levels = [item.strip() for item in (level or "").split(",") if item.strip()]
    try:
        data = read_log_file(
            name,
            limit=max(1, min(limit, 2000)),
            levels=levels,
            event=event,
            keyword=keyword,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="日志文件不存在") from exc
    return LogContentResponse(
        name=data["name"],
        scanned=data["scanned"],
        returned=data["returned"],
        entries=[LogEntry(**item) for item in data["entries"]],
    )


@router.delete(
    "/api/admin/logs/{name}",
    response_model=LogDeleteResponse,
    summary="删除单个日志文件",
    dependencies=[Depends(require_admin)],
)
def admin_log_delete(name: str) -> LogDeleteResponse:
    """删除指定日期的日志文件。"""
    try:
        delete_log_file(name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="日志文件不存在") from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"文件被占用，无法删除：{exc}") from exc
    return LogDeleteResponse(ok=True, name=name, deleted=1)
