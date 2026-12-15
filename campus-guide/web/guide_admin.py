"""向导事项编辑器。步骤用稳定 ID 绑定控件，调整顺序时保留输入。"""
import re
from collections.abc import Callable
from uuid import uuid4

import streamlit as st

BASE = "/api/admin/sop/matters"
STATES = {"draft": "草稿", "published": "已发布", "disabled": "已下架"}
TYPES = {"single_choice": "单选", "multiple_choice": "多选", "text": "简短文本", "number": "数字", "date": "日期"}


def _send(api: Callable, method: str, path: str = "", **kwargs) -> dict | None:
    status, data = api(method, BASE + path, admin=True, **kwargs)
    if 200 <= status < 300:
        return data
    detail = data.get("detail", data) if isinstance(data, dict) else data
    if isinstance(detail, list):
        detail = "；".join(item["msg"] for item in detail)
    st.error(f"事项操作失败（{status}）{detail}")
    return None


def _terms(value: str) -> list[str]:
    return [word.strip() for word in re.split(r"[,，、\n]", value) if word.strip()]


def _finish(message: str = "") -> None:
    st.session_state.pop("matter_editor", None)
    st.session_state.guide_notice = message
    st.rerun()


def _steps(items: list[dict], prefix: str) -> list[dict]:
    st.subheader("信息收集步骤")
    st.caption("仅收集非敏感办理条件。优先使用选择题，避免个人身份、账号和联系方式。")
    result = []
    for i, item in enumerate(items):
        key = prefix + item["id"]
        with st.container(border=True):
            title, up, down, remove = st.columns([4, 1, 1, 1])
            title.write(f"第 {i+1} 步")
            if up.button("上移", key=key + "up", disabled=i == 0):
                items.insert(i - 1, items.pop(i))
                st.rerun()
            if down.button("下移", key=key + "down", disabled=i == len(items) - 1):
                items.insert(i + 1, items.pop(i))
                st.rerun()
            if remove.button("删除", key=key + "remove"):
                items.pop(i)
                st.rerun()
            a, b = st.columns(2)
            label = a.text_input("信息名称", item.get("label", ""), key=key + "label", max_chars=80)
            kind = b.selectbox("输入类型", list(TYPES), index=list(TYPES).index(item.get("type", "single_choice")),
                               format_func=TYPES.get, key=key + "type")
            question = st.text_input("提问内容", item.get("question", ""), key=key + "question", max_chars=200)
            options = []
            if kind in ("single_choice", "multiple_choice"):
                options = _terms(st.text_input("选项（逗号分隔）", "、".join(item.get("options", [])), key=key + "opts"))
            hint = st.text_input("填写提示", item.get("placeholder", ""), key=key + "hint", max_chars=120)
            required = st.checkbox("必填", item.get("required", True), key=key + "required")
            result.append(dict(id=item["id"], label=label, question=question, type=kind, options=options,
                               placeholder=hint, required=required))
    if st.button("新增步骤", disabled=len(items) >= 20):
        items.append({"id": uuid4().hex})
        st.rerun()
    return result


def _editor(api: Callable, item: dict) -> None:
    key = item["editor_id"]
    st.subheader("编辑事项" if item.get("id") else "新增事项")
    name = st.text_input("事项名称", item.get("name", ""), max_chars=60, key=key + "name")
    desc = st.text_area("事项简介", item.get("description", ""), max_chars=300, key=key + "desc")
    aliases = st.text_input("匹配别名（逗号分隔）", "、".join(item.get("aliases", [])), key=key + "aliases")
    order = st.number_input("显示顺序", 0, 9999, item.get("sort_order", 0), key=key + "order")
    steps = _steps(item["steps"], key)
    st.subheader("智能问答配置")
    goal = st.text_area("提问目标", item.get("question_goal", ""), max_chars=500, key=key + "goal")
    hints = st.text_input("检索关键词（逗号分隔）", "、".join(item.get("search_keywords", [])), key=key + "terms")
    with st.expander("预览事项"):
        st.text(name)
        st.text(desc)
        for i, step in enumerate(steps, 1):
            st.text(f"{i}. {step['question']} · {TYPES[step['type']]} · " + ("必填" if step["required"] else "选填"))
            if step["options"]:
                st.text(" / ".join(step["options"]))
            if step["placeholder"]:
                st.caption(step["placeholder"])
    save, cancel = st.columns(2)
    if cancel.button("取消编辑"):
        _finish()
    action = {"published": "保存并更新线上事项", "disabled": "保存修改"}.get(item.get("status"), "保存草稿")
    if save.button(action, type="primary"):
        config = dict(name=name, description=desc, aliases=_terms(aliases), steps=steps, sort_order=order,
                      question_goal=goal, search_keywords=_terms(hints))
        if item.get("id"):
            saved = _send(api, "PUT", "/" + item["id"], json={"config": config, "revision": item["revision"]})
        else:
            saved = _send(api, "POST", json=config)
        if saved:
            _finish("已保存。线上事项已更新。" if saved["status"] == "published" else "已保存，可从列表发布。")


def render_admin_guides(api: Callable) -> None:
    if notice := st.session_state.pop("guide_notice", ""):
        st.success(notice)
    if item := st.session_state.get("matter_editor"):
        _editor(api, item)
        return
    if st.button("新增事项", type="primary"):
        st.session_state.matter_editor = {"editor_id": uuid4().hex, "steps": []}
        st.rerun()
    data = _send(api, "GET")
    if data is None:
        return
    a, b = st.columns([3, 1])
    query = a.text_input("搜索事项名称").strip().casefold()
    state = b.selectbox("事项状态", ["", *STATES], format_func=lambda s: STATES.get(s, "全部"))
    rows = [m for m in data["matters"] if (not state or m["status"] == state) and query in m["name"].casefold()]
    if not rows:
        st.info("暂无符合条件的事项。")
    for row in rows:
        path = "/" + row["id"]
        key = f"matter_{row['id']}_{row['revision']}"
        with st.container(border=True):
            title, edit, change, delete = st.columns([4, 1, 1, 1])
            title.text(row["name"])
            title.caption(f"{STATES[row['status']]} · {len(row['steps'])} 步")
            if edit.button("编辑", key=key + "edit"):
                st.session_state.matter_editor = dict(row, editor_id=uuid4().hex)
                st.rerun()
            live = row["status"] == "published"
            if change.button("下架" if live else "发布", key=key + "toggle"):
                if _send(api, "POST", path + ("/disable" if live else "/publish"), json={"revision": row["revision"]}):
                    _finish("事项已下架。" if live else "事项已发布。")
            if delete.button("删除", key=key + "delete"):
                st.session_state.delete_matter = key
            if st.session_state.get("delete_matter") == key:
                st.warning("将永久删除此事项并结束相关办理会话，无法恢复。")
                if st.button("确认彻底删除", key=key + "confirm"):
                    if _send(api, "DELETE", path, params={"confirm": row["id"], "revision": row["revision"]}):
                        st.session_state.pop("delete_matter")
                        _finish("事项已彻底删除。")
                if st.button("取消删除", key=key + "cancel"):
                    st.session_state.pop("delete_matter")
                    st.rerun()
