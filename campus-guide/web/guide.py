"""事项选择、条件收集及当前办理会话的生成结果。"""
import html
import time
from collections.abc import Callable

import streamlit as st

import config
from web.chat_stream import ChatStream


def start_guide(api_request: Callable, matter_id: str) -> None:
    previous = st.session_state.get("guide_state") or {}
    if previous and previous["matter_id"] == matter_id:
        st.session_state.page = "办事向导"
        st.rerun()
    result, state = api_request("POST", "/api/sop/start", json={"matter_id": matter_id})
    if result != 200 or not isinstance(state, dict):
        st.error("暂时无法启动该事项，请稍后再试。")
        return
    if previous:
        status, _ = api_request("POST", f"/api/sop/{previous['session_id']}/cancel", headers=_headers(previous))
        if status not in (200, 404):
            api_request("POST", f"/api/sop/{state['session_id']}/cancel", headers=_headers(state))
            st.error("原向导暂时无法结束，请稍后再试。")
            return
    clear_guide()
    st.session_state.guide_state = state
    st.session_state.page = "办事向导"
    st.rerun()


def render_matter_grid(api_request: Callable) -> None:
    st.markdown(
        '<div class="cg-page-kicker">SOP · STEP BY STEP</div>'
        '<div class="cg-matter-intro">今天要办什么事？</div>'
        '<div class="cg-page-desc">按步骤填写办理条件，系统将依据已生效资料生成办理指南。</div>',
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
            meta = f"需确认 {matter['step_count']} 项信息"
            st.markdown(
                f'<div class="cg-matter-card"><span class="cg-matter-number">{i + 1:02d}</span>'
                f'<div class="cg-matter-title">{html.escape(matter["name"])}</div>'
                f'<div class="cg-matter-desc">{html.escape(matter["description"])}</div>'
                f'<div class="cg-matter-meta">{meta}</div>'
                '</div>', unsafe_allow_html=True,
            )
            if st.button("开始办理", key=f'sop_start_{matter["id"]}', width="stretch",
                         type="primary", icon=":material/arrow_forward:"):
                start_guide(api_request, matter["id"])


def _headers(state: dict) -> dict:
    return {"X-Guide-Token": state["session_token"]}


def clear_guide() -> None:
    if stream := st.session_state.pop("guide_stream", None):
        stream.stop()
    for key in ("guide_state", "guide_result", "guide_error", "guide_sources"):
        st.session_state.pop(key, None)


def _submit(api: Callable, state: dict, action: str, value: str | list[str] = "") -> None:
    sid = state["session_id"]
    body = {"session_id": sid, "action": action, "value": value,
            "step_id": state["current_slot"], "revision": state["revision"]}
    status, data = api("POST", f"/api/sop/{sid}/step", json=body, headers=_headers(state))
    if status == 200:
        clear_guide()
        if data["status"] != "cancelled":
            st.session_state.guide_state = data
        st.rerun()
    if status == 404:
        clear_guide()
        st.session_state.guide_error = "事项已删除或会话已过期，请重新开始。"
        st.rerun()
    st.error(data.get("detail", "提交失败，请重试。") if isinstance(data, dict) else "提交失败，请重试。")


def _answer(step: dict, key: str) -> str | list[str]:
    kind, question = step["type"], step["question"]
    if step["placeholder"]:
        st.caption(step["placeholder"])
    if kind == "single_choice":
        return st.radio(question, step["options"], index=None, key=key) or ""
    if kind == "multiple_choice":
        return st.multiselect(question, step["options"], key=key)
    if kind == "date":
        day = st.date_input(question, value=None, key=key)
        return day.isoformat() if day else ""
    if kind == "number":
        number = st.number_input(question, value=None, step=1.0, format="%.4f", key=key)
        return "" if number is None else str(number)
    return st.text_input(question, max_chars=160, key=key).strip()


@st.fragment(run_every=60)
def monitor_guide(api: Callable) -> None:
    state = st.session_state.get("guide_state")
    if not state or time.monotonic() - st.session_state.get("guide_checked", -60) < 55:
        return
    status, _ = api("GET", f"/api/sop/{state['session_id']}", headers=_headers(state))
    st.session_state.guide_checked = time.monotonic()
    if status == 404:
        clear_guide()
        st.session_state.guide_error = "事项已删除或会话已过期，请重新开始。"
        st.rerun()


def render_guide(api: Callable, sources: Callable, search_results: Callable) -> None:
    if error := st.session_state.pop("guide_error", None):
        st.warning(error)
    state = st.session_state.get("guide_state")
    if not state:
        render_matter_grid(api)
        return
    status, latest = api("GET", f"/api/sop/{state['session_id']}", headers=_headers(state))
    st.session_state.guide_checked = time.monotonic()
    if status == 404:
        clear_guide()
        st.session_state.guide_error = "事项已删除或会话已过期，请重新开始。"
        st.rerun()
    if status == 200:
        state = st.session_state.guide_state = latest
    elif not st.session_state.get("guide_stream"):
        st.error("暂时无法核对办理会话，请稍后刷新。")
        st.button("刷新办理会话")
        return
    st.subheader(state["matter_name"])
    slots, labels = state["slots"], state["labels"]
    if state["status"] == "active":
        left, right = st.columns([1, 2])
        with left.container(border=True):
            st.metric("办理进度", f"{len(slots) + 1} / {len(labels)}")
            for name, answer in slots.items():
                st.text(f"{labels[name]} · {answer or '已跳过'}")
            if st.button("取消办理"):
                _submit(api, state, "cancel")
        with right.container(border=True):
            step = state["current_step"]
            final = len(state["missing_slots"]) == 1
            st.caption("只填非敏感条件，回答仅用于当前会话。请勿输入姓名、学号或联系方式。")
            if final:
                st.info("请核对已填信息。提交后将使用这些条件和命中资料调用 DeepSeek。")
            value = _answer(step, f"guide_input_{state['session_id']}_{state['revision']}")
            a, b, c = st.columns([2, 1, 1])
            if a.button("提交并生成办理指南" if final else "下一步", type="primary",
                        disabled=step["required"] and not value):
                _submit(api, state, "answer", value)
            if b.button("上一步", disabled=not slots):
                _submit(api, state, "back")
            if c.button("重来", disabled=not slots):
                _submit(api, state, "restart")
        return
    if state["status"] == "ready" and not any(
        st.session_state.get(key) for key in ("guide_stream", "guide_result")
    ):
        params = {k: state[k] for k in ("session_id", "session_token", "generation_id")}
        st.session_state.guide_stream = ChatStream(config.api_base_url(), state["matter_name"], None, guide=params)
    if st.session_state.get("guide_stream"):
        _stream_progress(sources)
    else:
        _result(api, state, sources, search_results)


def stop_guide_stream() -> None:
    if job := st.session_state.pop("guide_stream", None):
        job.stop()
        job.poll()
        st.session_state.guide_result = job.final or job.partial("已停止生成。")


@st.fragment(run_every=0.25)
def _stream_progress(sources: Callable) -> None:
    job = st.session_state.get("guide_stream")
    if not job:
        return
    if job.poll():
        st.session_state.guide_result = job.final or job.partial(job.error or "连接已结束，请重新生成。")
        st.session_state.pop("guide_stream")
        st.rerun()
    st.caption(f"{job.stage} · 已用时 {job.elapsed_ms() // 1000} 秒")
    for part in job.sections.values():
        if part["answer"]:
            st.text(part["answer"])
    if job.citations:
        sources(list(job.citations.values()), "guide_stream")
    if st.button("停止生成", key="guide_stop"):
        stop_guide_stream()
        st.rerun()


def _result(api: Callable, state: dict, sources: Callable, search_results: Callable) -> None:
    result = st.session_state.get("guide_result") or {}
    if result.get("result_status") in ("interrupted", "unavailable", "partial"):
        st.warning("办理指南尚不完整，可修改信息、重新生成或手动查看相关资料。")
    if not result.get("sections"):
        st.text(result.get("answer") or "未收到完整结果，请重新生成。")
    for section in result.get("sections", []):
        if section["status"] == "conflict":
            st.warning("资料存在差异，请向主管部门核实。")
        st.text(section["answer"])
    citations = result.get("citations", [])
    if citations:
        sources(citations, "guide")
        lines = [state["matter_name"], "办理指南 · " + (
            "已核验" if result["result_status"] == "answered" else "内容不完整，请核对原文")]
        lines.extend(part["answer"] for part in result["sections"] if part.get("citation_indices") or part.get("answer"))
        lines.append("参考出处")
        for item in citations:
            page = f"第 {item['page']} 页" if item.get("page") else ""
            lines.append(f"[{item['idx']}] {item['doc_title']} {item.get('section_path', '')} {page}")
        st.download_button("导出办理指南", "\n".join(lines), file_name="办理指南.txt", mime="text/plain")
    if st.button("查看相关资料"):
        code, data = api("POST", "/api/search", json={"query": state["matter_name"]})
        if code == 200:
            st.session_state.guide_sources = {"query": state["matter_name"], "chunks": data["chunks"]}
        else:
            st.error("暂时无法检索资料。")
    if st.session_state.get("guide_sources"):
        search_results(st.session_state.guide_sources)
    a, b, c = st.columns(3)
    if a.button("修改信息"):
        _submit(api, state, "back")
    if b.button("重新生成"):
        _submit(api, state, "regenerate")
    if c.button("返回事项列表"):
        _submit(api, state, "cancel")
