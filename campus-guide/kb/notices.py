# -*- coding: utf-8 -*-
"""通知存储：管理员手动发布，知识库文档变动时自动生成。

数据存于 data/notices.json（运行时数据，不提交 Git）。
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
NOTICES_PATH = DATA_DIR / "notices.json"
CATEGORIES = ["教务", "后勤", "财务", "学工", "其他"]
STATE_ONLINE = "上线"
STATE_OFFLINE = "已下线"
STATE_EXPIRED = "已过期"
_LOCK = threading.RLock()

_DEPT_KEYWORDS = {
    "教务": ("教务", "教学", "考试", "学籍"),
    "后勤": ("后勤", "总务", "保卫", "宿管", "饮食"),
    "财务": ("财务", "计财", "资产"),
    "学工": ("学工", "学生", "团委", "招生就业"),
}


def guess_category(dept: str | None) -> str:
    """按发布部门名称推测通知分类。"""
    text = dept or ""
    for category, words in _DEPT_KEYWORDS.items():
        if any(word in text for word in words):
            return category
    return "其他"


def _load(*, strict: bool = False) -> list[dict[str, Any]]:
    if not NOTICES_PATH.exists():
        return []
    try:
        data = json.loads(NOTICES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        if strict:
            raise
        return []
    return list(data.get("notices", []))


def _save(notices: list[dict[str, Any]]) -> None:
    NOTICES_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = NOTICES_PATH.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps({"notices": notices}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temporary, NOTICES_PATH)


def _state(notice: dict[str, Any]) -> str:
    """计算通知当前状态：已下线优先，其次按截止日期判断是否过期。"""
    if notice.get("status") == STATE_OFFLINE:
        return STATE_OFFLINE
    expires_at = notice.get("expires_at")
    if expires_at and str(expires_at) < date.today().isoformat():
        return STATE_EXPIRED
    return STATE_ONLINE


def _view(notice: dict[str, Any]) -> dict[str, Any]:
    result = dict(notice)
    result["state"] = _state(notice)
    return result


def _ordered(notices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """置顶在前，其次按发布时间从新到旧。"""
    newest_first = sorted(notices, key=lambda item: str(item.get("publish_at", "")), reverse=True)
    return sorted(newest_first, key=lambda item: 0 if item.get("pinned") else 1)


def validate_fields(
    title: str | None = None,
    content: str | None = None,
    category: str | None = None,
    expires_at: str | None = None,
) -> None:
    """校验字段，不合法时抛出 ValueError。"""
    if title is not None and not title.strip():
        raise ValueError("标题不能为空")
    if title is not None and len(title.strip()) > 60:
        raise ValueError("标题不能超过 60 字")
    if content is not None and not content.strip():
        raise ValueError("正文不能为空")
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"分类需为：{'、'.join(CATEGORIES)}")
    if expires_at:
        try:
            datetime.strptime(expires_at, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("截止日期需为 YYYY-MM-DD") from exc


def create_notice(
    title: str,
    content: str,
    dept: str | None = None,
    category: str = "其他",
    pinned: bool = False,
    expires_at: str | None = None,
    doc_id: str | None = None,
    doc_title: str | None = None,
    link: str | None = None,
    source: str = "手动",
    event_id: str | None = None,
) -> dict[str, Any]:
    """新增一条通知并返回。"""
    expires_at = (expires_at or "").strip() or None
    validate_fields(title, content, category, expires_at)
    notice = {
        "notice_id": f"n_{event_id or uuid.uuid4().hex[:10]}",
        "title": title.strip(),
        "content": content.strip(),
        "dept": (dept or "").strip() or None,
        "category": category,
        "pinned": bool(pinned),
        "publish_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "expires_at": expires_at,
        "doc_id": doc_id or None,
        "doc_title": doc_title or None,
        "link": (link or "").strip() or None,
        "source": source,
        "status": STATE_ONLINE,
    }
    with _LOCK:
        notices = _load()
        if event_id:
            for existing in notices:
                if existing["notice_id"] == notice["notice_id"]:
                    return _view(existing)
        notices.append(notice)
        _save(notices)
    return _view(notice)


def update_notice(notice_id: str, **fields: Any) -> dict[str, Any]:
    """更新通知字段；通知不存在时抛出 KeyError。"""
    allowed = {
        "title", "content", "dept", "category", "pinned",
        "expires_at", "doc_id", "doc_title", "link", "status",
    }
    changes = {key: value for key, value in fields.items() if key in allowed and value is not None}
    if "expires_at" in changes:
        changes["expires_at"] = str(changes["expires_at"]).strip() or None
    if changes.get("status") not in (None, STATE_ONLINE, STATE_OFFLINE):
        raise ValueError("状态需为 上线 或 已下线")
    validate_fields(
        changes.get("title"),
        changes.get("content"),
        changes.get("category"),
        changes.get("expires_at"),
    )
    with _LOCK:
        notices = _load()
        for notice in notices:
            if notice.get("notice_id") == notice_id:
                for key, value in changes.items():
                    notice[key] = value.strip() if isinstance(value, str) and key in ("title", "content") else value
                _save(notices)
                return _view(notice)
    raise KeyError("通知不存在")


def delete_notice(notice_id: str) -> None:
    """删除通知；不存在时抛出 KeyError。"""
    with _LOCK:
        notices = _load()
        kept = [item for item in notices if item.get("notice_id") != notice_id]
        if len(kept) == len(notices):
            raise KeyError("通知不存在")
        _save(kept)


def list_notices(
    include_hidden: bool = False,
    category: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """返回通知列表。

    Args:
        include_hidden: True 时包含已下线与已过期（管理端使用）。
        category: 只返回该分类。
        limit: 最多返回条数。
    """
    with _LOCK:
        notices = _load()
    views = [_view(item) for item in _ordered(notices)]
    if not include_hidden:
        views = [item for item in views if item["state"] == STATE_ONLINE]
    if category:
        views = [item for item in views if item.get("category") == category]
    return views[:limit] if limit else views


def remove_document_links(doc_id: str, *, purge: bool = True) -> None:
    """撤下关联通知。清理文档时删除自动通知，手动通知解除关联并下线。"""
    with _LOCK:
        notices = _load(strict=True)
        changed = False
        kept = []
        for notice in notices:
            if notice.get("doc_id") == doc_id:
                changed = True
                if purge and notice.get("source") == "自动":
                    continue
                notice["status"] = STATE_OFFLINE
                if purge:
                    notice.update(doc_id=None, doc_title=None, link=None)
            kept.append(notice)
        if changed:
            _save(kept)


def add_auto_notice(
    event: str, doc: dict[str, Any], detail: str = "", *, event_id: str | None = None,
) -> dict[str, Any] | None:
    """文档变动时自动生成通知；失败时静默返回 None，不影响入库。

    Args:
        event: 新文档发布 / 版本更新 / 文档失效。
        doc: 文档信息，需含 doc_id、title，可含 dept、effective_date、source_url。
        detail: 追加说明。
    """
    title = str(doc.get("title") or "未命名文档")
    label = f"【{event}】"
    dept = doc.get("dept")
    if event == "新文档发布":
        body = f"《{title}》已发布"
        if doc.get("effective_date"):
            body += f"，生效日期 {doc['effective_date']}"
        body += "。可以直接向百事通提问相关问题。"
    elif event == "版本更新":
        body = f"《{title}》有了新版本，旧版本已不再用于回答，请以新版为准。"
    else:
        body = f"《{title}》已失效，不再用于回答问题。"
    if detail:
        body += detail
    try:
        return create_notice(
            title=label + title[:60 - len(label)],
            content=body,
            dept=dept,
            category=guess_category(dept),
            doc_id=doc.get("doc_id"),
            doc_title=title,
            link=doc.get("source_url"),
            source="自动",
            event_id=event_id,
        )
    except Exception:  # noqa: BLE001
        if event_id:
            raise
        return None
