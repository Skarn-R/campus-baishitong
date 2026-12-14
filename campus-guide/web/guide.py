"""办事向导的事项选择页。"""
from collections.abc import Callable

import streamlit as st


def start_guide(api_request: Callable, matter_id: str) -> None:
    previous = st.session_state.get("guide_state") or {}
    if previous.get("status") == "active" and previous["matter_id"] == matter_id:
        st.session_state.page = "办事向导"
        st.rerun()
    result, state = api_request("POST", "/api/sop/start", json={"matter_id": matter_id})
    if result != 200 or not isinstance(state, dict):
        st.error("暂时无法启动该事项，请稍后再试。")
        return
    if previous.get("status") == "active":
        status, _ = api_request("POST", f"/api/sop/{previous['session_id']}/cancel")
        if status not in (200, 404):
            api_request("POST", f"/api/sop/{state['session_id']}/cancel")
            st.error("原向导暂时无法结束，请稍后再试。")
            return
    st.session_state.guide_state = state
    st.session_state.page = "办事向导"
    st.rerun()


def render_matter_grid(api_request: Callable) -> None:
    st.markdown(
        '<div class="cg-page-kicker">SOP · STEP BY STEP</div>'
        '<div class="cg-matter-intro">今天要办什么事？</div>'
        '<div class="cg-page-desc">选择事项，按步骤核对信息。确认完成后，你可以勾选并导出材料清单。</div>',
        unsafe_allow_html=True,
    )
    status, data = api_request("GET", "/api/matters")
    if status != 200 or not isinstance(data, dict):
        st.error("暂时无法读取事项列表，请稍后重试。")
        st.button("重试", icon=":material/refresh:")
        return
    matters = data.get("matters", [])
    if not matters:
        st.info("当前还没有配置可用事项。")
        return
    for i, matter in enumerate(matters):
        if i % 3 == 0:
            columns = st.columns(3)
        with columns[i % 3].container(border=True, key=f"cg-matter-{matter['id']}"):
            slots = matter.get("slots") or []
            meta = f"需确认 {len(slots)} 项信息" if slots else "逐项确认后生成清单"
            st.markdown(
                f'<div class="cg-matter-card"><span class="cg-matter-number">{i + 1:02d}</span>'
                f'<div class="cg-matter-title">{matter["name"]}</div>'
                f'<div class="cg-matter-desc">{matter.get("description") or "办理步骤与材料清单"}</div>'
                f'<div class="cg-matter-meta">{meta}</div>'
                '</div>', unsafe_allow_html=True,
            )
            st.caption("示例草稿 · 非学校正式规定", help=matter["draft_notice"])
            if st.button("开始办理", key=f'sop_start_{matter["id"]}', width="stretch",
                         type="primary", icon=":material/arrow_forward:"):
                start_guide(api_request, matter["id"])
