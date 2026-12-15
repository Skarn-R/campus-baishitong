"""使用知识库管理 API 的 Streamlit 页面。"""
from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any

import streamlit as st

from web import publication

BASE = "/api/admin/kb"
STATES = {
    "": "全部", "draft": "草稿", "review": "待发布", "scheduled": "待生效", "active": "有效",
    "superseded": "已被替代", "disabled": "已失效", "expired": "已过期", "trash": "回收站",
    "purging": "正在清理",
}
Request = Callable[..., tuple[int, Any]]
FIELDS = {"department": "发布部门", "effective_date": "生效日期", "expiration_date": "失效日期", "title": "文档标题"}
SOURCES = {"extracted": "原文识别", "derived": "依据原文推算", "default": "默认上传日", "publication": "暂用发布日期",
           "adjusted": "冲突调整", "manual": "人工填写", "missing": "未识别", "filename": "原文件名"}
CONFIDENCE = {"high": "高", "medium": "中", "low": "低", "missing": "无"}


def request(api: Request, method: str, path: str, **options: Any) -> Any:
    status, payload = api(method, BASE + path, admin=True, **options)
    if 200 <= status < 300:
        return payload
    detail = payload.get("detail", payload) if isinstance(payload, dict) else payload
    st.error(f"操作失败（{status}） {detail}")
    return None


def upload(api: Request) -> None:
    with st.expander("上传公开资料"):
        with st.form("knowledge_upload", clear_on_submit=True):
            files = st.file_uploader("原始文件", type=["pdf", "docx", "txt", "md"], accept_multiple_files=True)
            source = st.text_input("公开来源链接（可选）")
            st.caption("逐份识别标题、发布部门、发布日期和有效期。缺少生效日时暂用发布日期，其次用北京时间上传日。")
            with st.container():
                st.caption("手动指定属性（可选，应用于本批全部文件）")
                dept = st.text_input("发布部门", placeholder="自动识别")
                columns = st.columns(2)
                effective = columns[0].date_input("生效日期", value=None)
                expiration = columns[1].date_input("失效日期（当天起不可用）", value=None)
            public = st.checkbox("我确认所选文件均可公开")
            if st.form_submit_button("提交草稿"):
                if not files or not public:
                    st.error("请选择文件并确认资料可公开。")
                    return
                data = {"dept": dept.strip(), "source_url": source}
                if effective:
                    data["effective_date"] = effective.isoformat()
                if expiration:
                    data["expiration_date"] = expiration.isoformat()
                for file in files:
                    payload = request(
                        api, "POST", "/documents", files={"file": (file.name, file, file.type)},
                        data=data,
                    )
                    if payload:
                        label = "（内容与已有原件重复）" if payload["duplicate"] else ""
                        st.success(f"{file.name} 已进入解析队列{label}。")


def _show_processing(api: Request, path: str, revision: dict) -> None:
    params = {"processing": revision["id"], "limit": 20}
    for warning in revision["warnings"]:
        st.warning(warning)
    with st.expander("解析结果与知识块"):
        offset = (st.number_input("预览页", min_value=1, step=1, key=f"preview_{revision['id']}") - 1) * 20
        params["offset"] = offset
        columns = st.columns(2)
        with columns[0]:
            st.markdown("**原文结构**")
            data = request(api, "GET", path + "/blocks", params=params)
            if data:
                for block in data["blocks"]:
                    st.caption(f"第 {block['page']} 页" if block["page"] else "原文")
                    st.text(block["text"])
        with columns[1]:
            st.markdown("**知识块**")
            data = request(api, "GET", path + "/chunks", params=params)
            if data:
                st.caption(f"共 {data['total']} 块")
                for chunk in data["chunks"]:
                    st.caption(f"{chunk['section_path']} {chunk['article_number'] or ''}")
                    st.text(chunk["text"])


def _metadata(info: dict) -> None:
    row = info["document"]
    sources = row["metadata_sources"].get("sources", {})
    result = info["metadata_extraction"]
    if result:
        rows = []
        publication = result.get("publish_date")
        if publication and publication["value"]:
            st.caption(f"原文发布日期 · {publication['value']}（{SOURCES[publication['source']]}）")
        for field, label in FIELDS.items():
            item = result[field]
            suggestion = item["value"] or ("长期有效" if item["source"] == "extracted" else "未识别")
            rows.append({"属性": label, "当前值": row[field] or "未填写",
                         "当前来源": SOURCES.get(sources.get(field), "历史记录"),
                         "解析建议": suggestion, "建议来源": SOURCES[item["source"]],
                         "可信度": CONFIDENCE[item["confidence"]]})
        st.dataframe(rows, hide_index=True)
        with st.expander("查看识别依据"):
            evidence = dict(FIELDS)
            if publication and publication["candidates"]:
                evidence["publish_date"] = "发布日期"
            for field, label in evidence.items():
                item = result[field]
                st.markdown(f"**{label}**")
                if item["reason"]:
                    st.text(item["reason"])
                for candidate in item["candidates"]:
                    location = f"第 {candidate['page']} 页 " if candidate["page"] else ""
                    if candidate["block_index"] is not None:
                        location += f"原文块 {candidate['block_index'] + 1}"
                    st.text(f"{location} {candidate['value'] or '长期有效'} · "
                            f"{CONFIDENCE[candidate['confidence']]}可信度 {candidate['reason']}")
                    st.text(candidate["text"])
                if not item["reason"] and not item["candidates"]:
                    st.caption("未识别到明确依据")
        for warning in result["warnings"]:
            st.warning(warning)
    for issue in info["metadata_validation"]["issues"]:
        st.warning(issue)


def _edit(api: Request, path: str, row: dict, processing: str | None = None) -> None:
    with st.expander("编辑元数据"), st.form(f"edit_{row['id']}_{row['metadata_revision']}_{processing}"):
        title = st.text_input("标题", row["title"] or "")
        department = st.text_input("发布部门", row["department"] or "")
        effective = st.text_input("生效日期（YYYY-MM-DD）", row["effective_date"] or "")
        expiration = st.text_input("失效日期（当天起不可用，可选）", row["expiration_date"] or "")
        label = st.text_input("版本名称（可选）", row["version_label"] or "")
        source = st.text_input("公开来源链接", row["source_url"] or "")
        audience = st.text_input("适用人群（逗号分隔）", "，".join(row["audience"]))
        confirm = processing and st.checkbox("已核对当前处理版本的标题、部门、日期及调整依据")
        if st.form_submit_button("保存"):
            if request(api, "PATCH", path, json={
                "revision": row["metadata_revision"], "title": title, "department": department,
                "effective_date": effective.strip() or None, "expiration_date": expiration.strip() or None,
                "confirm_processing": processing if confirm else None, "source_url": source or None,
                "audience": [item.strip() for item in audience.replace("，", ",").split(",") if item.strip()],
                "version_label": label or None,
            }):
                st.rerun()


def _publication(api: Request, path: str, row: dict, processing: str, validation: dict) -> None:
    if not validation["can_publish_after_confirmation"]:
        st.button("提交发布", disabled=True, key=f"publish_{row['id']}")
        return
    query = st.text_input("按名称或部门查找要替代的现行版本", key=f"replace_{row['id']}")
    options = {}
    if query:
        response = request(api, "GET", "/documents", params={"status": "active", "query": query})
        if response:
            options = {f"{item['title']} · {item['department']} · {item['id']}": item["id"]
                       for item in response["documents"] if item["id"] != row["id"]}
    replace = st.selectbox("版本关系", ["不替代其他文档", *options], key=f"relationship_{row['id']}")
    confirmed = st.checkbox("已核对原文、知识块、部门和有效期，并确认当前采用的值",
                            key=f"confirm_publish_{processing}_{row['metadata_revision']}_{replace}")
    if st.button("提交发布", disabled=not confirmed, key=f"publish_{row['id']}"):
        result = request(api, "POST", path + "/publish", json={
            "processing_id": processing, "revision": row["metadata_revision"], "replaces": options.get(replace),
            "confirm_metadata": confirmed,
        })
        if result:
            st.success(f"发布任务已排队 {result['task_id']}")


def _detail(api: Request, doc_id: str, file_request: Callable[[str], tuple[str, bytes] | None]) -> None:
    path = f"/documents/{doc_id}"
    info = request(api, "GET", path)
    if not info:
        return
    row = info["document"]
    st.subheader(row["title"] or row["original_name"] or doc_id)
    st.caption(f"{STATES.get(row['status'], row['status'])} · {row['department'] or '部门未填写'}")
    if row["file_id"] and st.toggle("查看或下载原件", key=f"file_{doc_id}"):
        file = file_request(BASE + path + "/file")
        if file:
            name, body = file
            if name.lower().endswith((".txt", ".md")):
                try:
                    preview = body.decode("utf-8-sig")
                except UnicodeDecodeError:
                    preview = body.decode("gb18030", errors="replace")
                st.code(preview[:20000])
            if name.lower().endswith(".pdf"):
                import pymupdf

                try:
                    with pymupdf.open(stream=body, filetype="pdf") as pdf:
                        if not pdf.needs_pass and len(pdf):
                            page = st.number_input("原件页码", min_value=1, max_value=len(pdf), key=f"pdf_{doc_id}")
                            st.image(pdf[page - 1].get_pixmap().tobytes("png"))
                except (RuntimeError, ValueError):
                    st.warning("无法预览此 PDF，可下载原件检查。")
            st.download_button("下载原件", body, file_name=name)
    if not info["processing"] and row["status"] == "draft":
        _edit(api, path, row)
    if info["processing"]:
        revisions = {item["id"]: item for item in info["processing"]}
        selected = st.selectbox("处理版本", list(revisions), key=f"processing_{doc_id}",
                                format_func=lambda key: revisions[key]["created_at"] +
                                (" · 正在使用" if key == row["processing_id"] else ""))
        if selected != row["processing_id"]:
            info = request(api, "GET", path, params={"processing": selected})
            if not info or info["document"]["metadata_revision"] != row["metadata_revision"]:
                st.warning("文档已更新，请刷新后重新核对。")
                return
        _metadata(info)
        if row["status"] in {"review", "disabled", "expired"}:
            _edit(api, path, row, selected)
        _show_processing(api, path, revisions[selected])
        if row["status"] in {"review", "active", "disabled"} and st.button(
            "按当前规则重新切块", key=f"rechunk_{doc_id}"
        ):
            if request(api, "POST", path + "/rechunk", json={"processing_id": selected}):
                st.success("切块任务已排队。")
        if row["status"] in {"review", "active", "disabled", "superseded", "expired"}:
            _publication(api, path, row, selected, info["metadata_validation"])
    for title, data in (("版本历史", info["versions"]), ("操作记录", info["audit"])):
        with st.expander(title):
            st.dataframe(data, hide_index=True)
    if row["status"] in {"draft", "review", "active", "disabled"}:
        if st.button("重新解析", key=f"reparse_{doc_id}") and request(api, "POST", path + "/reparse"):
            st.success("重新解析任务已排队。")
    if row["status"] in {"active", "scheduled"}:
        if st.button("禁用", key=f"disable_{doc_id}") and request(api, "POST", path + "/disable"):
            st.rerun()
    if row["status"] in {"trash", "purging"}:
        if row["status"] == "trash" and st.button("恢复", key=f"restore_{doc_id}"):
            if request(api, "POST", f"/trash/{doc_id}/restore"):
                st.rerun()
        st.caption(f"在线原件及所有处理版本将被清理。当前处理版本有 {len(info['processing'])} 个记录。")
        confirm = st.checkbox("确认彻底删除在线原件、正文与向量", key=f"purge_check_{doc_id}")
        if st.button("彻底删除", disabled=not confirm, key=f"purge_{doc_id}"):
            if request(api, "DELETE", f"/trash/{doc_id}/purge", params={"confirm": doc_id}):
                st.success("清理任务已排队。")
    elif row["status"] != "purged":
        confirm = st.checkbox("确认移入回收站", key=f"trash_check_{doc_id}")
        if st.button("移入回收站", disabled=not confirm, key=f"trash_{doc_id}"):
            if request(api, "DELETE", path):
                st.rerun()


def render_documents(api: Request, file_request: Callable[[str], tuple[str, bytes] | None]) -> None:
    summary = request(api, "GET", "/overview")
    if summary:
        columns = st.columns(4)
        states = summary["documents_by_status"]
        for column, label, count in zip(columns, ("有效", "待发布", "待生效", "失败任务"),
                                        (states.get("active", 0), states.get("review", 0),
                                         states.get("scheduled", 0), summary["failed_tasks"])):
            column.metric(label, count)
    upload(api)
    st.button("刷新文档与索引", key="knowledge_refresh")
    search, status, p = st.columns([3, 2, 1])
    query = search.text_input("搜索标题、文件名或部门")
    state = status.selectbox("文档状态", list(STATES), format_func=STATES.__getitem__)
    page = p.number_input("页码", min_value=1, step=1)
    filters = {"query": query, "limit": 20, "offset": (page - 1) * 20}
    if state:
        filters["status"] = state
    data = request(api, "GET", "/documents", params=filters)
    if data:
        st.caption(f"共 {data['total']} 份文档")
        rows = {row["id"]: row for row in data["documents"]}
        publication.selection(partial(request, api), rows, filters, data["total"])
        if rows:
            st.dataframe([{
                "文档": item["title"] or item["original_name"], "发布部门": item["department"] or "待补充",
                "生效日期": item["effective_date"] or "待补充",
                "失效日期": item["expiration_date"] or (
                    "长期有效" if item["metadata_sources"].get("sources", {}).get("expiration_date") == "extracted"
                    else "未指定"),
                "状态": STATES.get(item["status"], item["status"]),
                "校验结果": "，".join(item["metadata_validation"]["issues"]) or (
                    {"default": "默认上传日", "publication": "暂用发布日期"}.get(
                        item["metadata_sources"].get("sources", {}).get("effective_date"), "正常")),
            } for item in rows.values()], hide_index=True)
            selected = st.selectbox("查看文档", list(rows), format_func=lambda key: (
                f"{rows[key]['title'] or rows[key]['original_name']} · "
                f"{rows[key]['department'] or '待补充'} · {STATES.get(rows[key]['status'], rows[key]['status'])}"
            ))
            _detail(api, selected, file_request)
    with st.expander("索引维护"):
        state = request(api, "GET", "/indexes/status")
        if state:
            st.caption("向量索引可用" if state["available"] else "向量索引不可用，当前使用关键词检索")
            st.dataframe(state["generations"], hide_index=True)
        for column, mode, label in zip(st.columns(2), ("incremental", "full"), ("补齐缺失索引", "全量重建索引")):
            if column.button(label) and request(api, "POST", "/indexes/rebuild", params={"mode": mode}):
                st.success("索引任务已排队。")
        if st.button("检查索引") and request(api, "POST", "/indexes/check"):
            st.success("检查任务已排队，请在入库任务查看结果。")


def render_tasks(api: Request) -> None:
    st.button("刷新任务", key="knowledge_tasks_refresh")
    publication.history(partial(request, api))
    page = st.number_input("任务页码", min_value=1, step=1)
    result = request(api, "GET", "/tasks", params={"limit": 30, "offset": (page - 1) * 30})
    if result is None:
        return
    for task in result["tasks"]:
        label = task["title"] or task["file"] or {"index": "索引更新", "purge": "彻底删除"}.get(task["kind"], "知识库任务")
        with st.expander(f"{label} · {task['stage']}"):
            st.caption(f"{task['id']} · 执行 {task['attempts']} 次 · {task['created_at']}")
            if task["total"]:
                st.progress(min(1.0, task["done"] / task["total"]))
            if task["message"]:
                st.text(task["message"])
            action = "retry" if task["status"] in {"failed", "cancelled"} else "cancel"
            if task["status"] != "completed" and st.button(
                "重试" if action == "retry" else "取消", key=f"job_{task['id']}",
                disabled=bool(task["cancel_requested"]) and action == "cancel",
            ):
                if request(api, "POST", f"/tasks/{task['id']}/{action}"):
                    st.rerun()
    if not result["tasks"]:
        st.info("没有匹配的入库任务。")
