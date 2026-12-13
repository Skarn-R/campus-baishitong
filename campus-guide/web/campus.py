"""校园速查、校园生活及其管理页面。"""
from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from html import escape
from typing import Any
from uuid import uuid4

import streamlit as st

_SECTIONS = {"quick": "校园速查", "life": "校园生活"}
_Request = Callable[..., dict[str, Any]]


def _matching_items(category: dict, query: str) -> list[dict]:
    if not query or any(query in category[key].casefold() for key in ("name", "description")):
        return category["items"]
    return [
        item for item in category["items"]
        if any(query in item[key].casefold() for key in ("title", "location", "content"))
    ]


def _render_group(section: str, group: dict, items: list[dict]) -> None:
    rows = [f'<section class="cg-directory cg-{section}"><h3>{escape(group["name"])}</h3>']
    if group["description"]:
        rows.append(f'<div class="intro">{escape(group["description"])}</div>')
    for item in items:
        badge = '<span class="cg-badge medium">示例 · 非正式信息</span>' if item["is_sample"] else ''
        place = escape(item["location"])
        rows.append(
            '<article class="entry"><div class="identity">'
            f'<strong>{escape(item["title"])}</strong>{badge}'
            + (f'<div class="place">地点：{place}</div>' if place else '')
            + f'</div><div class="copy">{escape(item["content"])}</div></article>'
        )
    rows.append('</section>')
    st.html(''.join(rows))


def render_campus(section: str, request: _Request) -> None:
    """按后台栏目生成分类栏，当前分类和关键词共同筛选条目。"""
    prefix = f"campus_{section}"
    quick = section == "quick"
    kicker, desc = (
        ("QUICK LOOKUP · CAMPUS DIRECTORY", "电话、窗口、开放时间与楼栋，按分类直接查。")
        if quick else
        ("CAMPUS LIFE · LOCAL GUIDE", "拍照、吃饭与新生采购，按专题一路读下去。")
    )
    st.markdown(
        f'<div class="cg-page-kicker">{kicker}</div>'
        f'<div class="cg-page-title">{_SECTIONS[section]}</div>'
        f'<div class="cg-page-desc">{desc}</div>',
        unsafe_allow_html=True,
    )
    try:
        categories = request("GET", f"/api/campus/{section}")["categories"]
    except RuntimeError as exc:
        st.error(str(exc))
        st.button("重试", key=f"{prefix}_retry")
        return
    if not categories:
        st.info("暂无分类。")
        return
    names = {"": "全部" if quick else "全部专题", **{g["id"]: g["name"] for g in categories}}
    key = f"{prefix}_filter"
    if st.session_state.get(key) not in names:
        st.session_state.pop(key, None)
    selected = st.segmented_control(
        "分类" if quick else "专题", list(names), format_func=names.get, default="",
        key=key, label_visibility="collapsed",
    )
    query = st.text_input(
        "关键词", placeholder="搜索电话、窗口、时间或楼栋" if quick else "搜索地点、美食或店铺",
        key=f"{prefix}_search", label_visibility="collapsed",
    ).strip().casefold()
    groups = [(g, _matching_items(g, query)) for g in categories if not selected or g["id"] == selected]
    total = sum(len(items) for _, items in groups)
    if not total:
        st.info("没有匹配的条目，请更换关键词或分类。" if query else "暂无内容。")
        return
    if quick or query:
        st.caption(f"共 {total} 条{'匹配结果' if query else '信息'}")
    for group, items in groups:
        if items:
            _render_group(section, group, items)


def _select(rows: list[dict], field: str, label: str, key: str) -> dict | None:
    names = {row["id"]: f"{i}. {row[field]}" for i, row in enumerate(rows, 1)}
    names[""] = f"＋ 新增{label}"
    if st.session_state.get(key) not in names:
        st.session_state.pop(key, None)
    selected = st.selectbox(label, list(names), format_func=names.get, key=key)
    return next((row for row in rows if row["id"] == selected), None)


def _edit(rows: list[dict], row: dict | None, key: str, *, category: bool) -> str | None:
    """仅修改待提交副本；返回提交后应选中的 ID，未提交则返回 None。"""
    label = "分类" if category else "条目"
    data = row or {}
    with st.form(f'{key}_{data.get("id", "")}'):
        if category:
            name = st.text_input("分类名称", data.get("name", ""), max_chars=50).strip()
            description = st.text_area("分类简介（选填）", data.get("description", ""), max_chars=300).strip()
        else:
            title = st.text_input("条目标题", data.get("title", ""), max_chars=100).strip()
            location = st.text_input("地点（选填）", data.get("location", ""), max_chars=200).strip()
            content = st.text_area("内容", data.get("content", ""), max_chars=5000, height=160).strip()
            sample = st.checkbox("示例信息（未经核实）", data.get("is_sample", True))
        save = st.form_submit_button(f"保存{label}", type="primary")
        if row:
            note = f'及其下的 {len(row["items"])} 条信息' if category else ""
            confirmed = st.checkbox(f"确认删除该{label}{note}")
            if st.form_submit_button(f"删除{label}"):
                if not confirmed:
                    st.warning("请先勾选删除确认框。")
                    return None
                rows.remove(row)
                return ""
        if not save:
            return None
        if category:
            if not name:
                st.warning("请填写分类名称。")
                return None
            data.update(name=name, description=description)
            data.setdefault("items", [])
        else:
            if not title or not content:
                st.warning("请填写条目标题及内容。")
                return None
            data.update(title=title, location=location, content=content, is_sample=sample)
        if not row:
            data["id"] = uuid4().hex
            rows.append(data)
        return data["id"]


def render_campus_admin(request: _Request) -> None:
    """每次保存一个分类或条目，提交打开表单时的完整版本。"""
    st.markdown(
        '<div class="cg-page-kicker">ADMIN · CAMPUS CONTENT</div>'
        '<div class="cg-page-title">校园内容管理</div>'
        '<div class="cg-page-desc">维护速查与生活专题的分类和条目；示例内容请保留示例标识。</div>',
        unsafe_allow_html=True,
    )
    section = st.radio("栏目", list(_SECTIONS), format_func=_SECTIONS.get, horizontal=True,
                       key="campus_admin_section")
    prefix = f"campus_admin_{section}"
    state = st.session_state
    snapshot = f"{prefix}_snapshot"
    category_key, item_key = f"{prefix}_category", f"{prefix}_item"
    refresh = st.button("重新加载", icon=":material/refresh:", key=f"{prefix}_reload",
                        help="放弃未保存的修改并读取最新内容")
    try:
        if refresh or snapshot not in state:
            state[snapshot] = request("GET", f"/api/campus/{section}")
        pending = state.pop(f"{prefix}_saved", None)
        if pending:
            key, selected = pending
            state[key] = selected
            st.success("保存成功。" if selected else "删除成功。")

        payload = deepcopy(state[snapshot])
        groups = payload["categories"]
        version = f'{prefix}_{payload["revision"]}'
        group = _select(groups, "name", "分类", category_key)
        changed = _edit(groups, group, f"{version}_category", category=True)
        target = category_key
        if changed is None and group:
            items = group["items"]
            item = _select(items, "title", "条目", item_key)
            changed = _edit(items, item, f'{version}_item_{group["id"]}', category=False)
            target = item_key
        if changed is not None:
            state[snapshot] = request("PUT", f"/api/admin/campus/{section}", admin=True, json=payload)
            state[f"{prefix}_saved"] = (target, changed)
            st.rerun()
    except RuntimeError as exc:
        st.error(str(exc))
