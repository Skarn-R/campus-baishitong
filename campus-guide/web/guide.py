"""办事向导的事项选择页。"""
from collections.abc import Callable

import streamlit as st


def render_matter_grid(api_request: Callable) -> None:
    st.subheader("办事向导")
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
        with columns[i % 3].container(border=True, height=248, gap="small"):
            with st.container(height=116, border=False, gap="small"):
                st.markdown(f'**{matter["name"]}**')
                st.write(matter.get("description") or "办理步骤与材料清单")
            st.caption("示例草稿，非学校正式规定", help=matter["draft_notice"])
            if st.button("开始办理", key=f'sop_start_{matter["id"]}', width="stretch", icon=":material/arrow_forward:"):
                result, state = api_request("POST", "/api/sop/start", json={"matter_id": matter["id"]})
                if result == 200 and isinstance(state, dict):
                    st.session_state.guide_state = state
                    st.rerun()
                st.error(f"无法开始向导：{result} {state}")
