"""批次选择只记录 ID，数量与可发布范围以服务器快照为准。"""
from collections.abc import Callable
from uuid import uuid4

import streamlit as st

LABELS = {"eligible": "可发布", "review": "需单份审核", "skipped": "已跳过", "queued": "排队中",
          "running": "执行中", "failed": "失败", "cancelled": "已取消", "active": "已生效", "scheduled": "待生效"}
PATH = "/publication-batches"


def show_report(report: dict) -> None:
    counts = report["counts"]
    st.write("　".join(f"{LABELS[key]} {value}" for key, value in counts.items()))
    submitted = sum(counts.get(key, 0) for key in ("queued", "running", "active", "scheduled", "failed", "cancelled"))
    if submitted:
        done = submitted - counts.get("queued", 0) - counts.get("running", 0)
        st.progress(done / submitted, text=f"发布任务 {done} / {submitted}")
    st.dataframe([{"文档": item["title"], "部门": item["department"], "生效日期": item["effective_date"],
                   "失效日期": item["expiration_date"], "结果": LABELS[item["status"]],
                   "说明": item["message"], "任务编号": item["task_id"]} for item in report["items"]],
                 hide_index=True)


def selection(request: Callable, rows: dict, filters: dict, total: int) -> None:
    state = st.session_state
    scope = (filters["query"], filters.get("status"))
    if state.get("batch_scope") != scope:
        if state.get("batch_ids") or state.get("batch_all"):
            st.info("筛选条件已改变，已清空原范围的选择。")
        state.batch_scope = scope
        state.batch_all = False
        state.batch_ids = set()
        state.batch_preview = None
        state.batch_token = uuid4().hex
    a, b, c = st.columns(3)
    if a.button("全选当前页"):
        if state.batch_all:
            state.batch_ids.difference_update(rows)
        else:
            state.batch_ids.update(rows)
        state.batch_token = uuid4().hex
        state.batch_preview = None
    select_all = b.button("全选筛选结果")
    clear = c.button("取消选择")
    if select_all or clear:
        state.batch_all = select_all
        state.batch_ids = set()
        state.batch_preview = None
        state.batch_token = uuid4().hex

    # 全选模式只保存排除项，跨页时以稳定 ID 恢复本页勾选。
    selected = set(rows) - state.batch_ids if state.batch_all else set(rows) & state.batch_ids
    chosen = st.multiselect(
        "本页参与批量发布的文档", list(rows), default=[key for key in rows if key in selected],
        format_func=lambda key: f"{rows[key]['title'] or rows[key]['original_name']} · {key[:8]}",
        key=f"batch_page_{state.batch_token}_{filters['offset']}",
    )
    if set(chosen) != selected:
        state.batch_ids.difference_update(rows)
        state.batch_ids.update(set(rows) - set(chosen) if state.batch_all else chosen)
        state.batch_preview = None
        state.batch_token = uuid4().hex
    count = max(0, total - len(state.batch_ids)) if state.batch_all else len(state.batch_ids)
    st.caption(f"已选择 {count} 份 · " + ("全部筛选结果，预检时锁定范围" if state.batch_all else "跨页选择"))
    if st.button("批量发布预检", disabled=not count):
        body = ({"mode": "filtered", "filters": {"query": scope[0], "status": scope[1]},
                 "excluded_ids": sorted(state.batch_ids)} if state.batch_all else
                {"mode": "selected", "version_ids": sorted(state.batch_ids)})
        state.batch_preview = request("POST", PATH + "/preview", json={**body, "request_id": uuid4().hex})
    preview = state.batch_preview
    if preview:
        show_report(preview)
        key = preview["id"]
        if preview["counts"].get("eligible"):
            confirmed = st.checkbox("已核对原件、知识块、部门及有效期，仅发布合格文档", key="confirmed_" + key)
            if st.button("确认发布合格文档", disabled=not confirmed, type="primary"):
                result = request("POST", f"{PATH}/{key}/submit", json={"confirm": True})
                if result:
                    state.batch_receipt = key
                    state.batch_ids = set()
                    state.batch_all = False
                    state.batch_preview = None
                    state.batch_token = uuid4().hex
                    st.rerun()
    if key := state.pop("batch_receipt", None):
        st.success(f"批次 {key} 已提交，请在入库任务查看逐份结果。")


def history(request: Callable) -> None:
    with st.expander("批量发布记录"):
        page = st.number_input("批次页码", min_value=1, step=1)
        data = request("GET", PATH, params={"offset": (page - 1) * 20})
        if data and data["batches"]:
            batches = {b["id"]: b for b in data["batches"]}
            key = st.selectbox("查看批次", list(batches), format_func=lambda k: (
                f"{batches[k]['submitted_at']} · {batches[k]['total']} 份 · {k}"))
            result = request("GET", f"{PATH}/{key}")
            if result:
                show_report(result)
        elif data:
            st.caption("本页暂无已提交批次。")
