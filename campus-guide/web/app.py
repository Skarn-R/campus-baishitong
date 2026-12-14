# -*- coding: utf-8 -*-
"""入口层：Streamlit 前端。

"""
from __future__ import annotations

import html
import json
import platform
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from theme import THEME_CSS  # noqa: E402
from guide import render_matter_grid  # noqa: E402
from chat import MODES, chat_context, render_mode_selector, render_search_results, render_sections  # noqa: E402
from chat_stream import ChatStream  # noqa: E402
from campus import render_campus, render_campus_admin  # noqa: E402
import config  # noqa: E402

API_BASE_URL = config.api_base_url()
SESSION_EXPIRED = "登录已过期，请重新登录。"
CAMPUS_PAGES = {"校园速查": "quick", "校园生活": "life"}
PAGES = ("对话", "办事向导", *CAMPUS_PAGES, "管理后台")
ADMIN_PAGES = ("概览", "知识库管理", "通知管理", "校园内容管理", "入库任务", "评测看板", "日志管理")
SUGGESTIONS = (
    ("差旅报销", "报销时限", "出差回校后多久内需要提交报销？"),
    ("校园卡补办", "挂失与补办", "校园卡丢失后怎么补办？"),
    ("缓考申请", "申请材料", "申请缓考需要准备哪些材料？"),
)
NOTICE_CATEGORIES = ["教务", "后勤", "财务", "学工", "其他"]

CSS = THEME_CSS

CAMPUS_ILLUSTRATION = """<div class="cg-hero-art" role="img" aria-label="校园建筑与绿荫插画">
<svg viewBox="0 0 560 250" xmlns="http://www.w3.org/2000/svg">
  <rect width="560" height="250" rx="10" fill="#E3EEE6"/>
  <circle cx="432" cy="54" r="25" fill="#EFD4A2"/>
  <path d="M0 176 Q100 139 205 178 T410 167 T560 176 V250 H0Z" fill="#C7DCC5"/>
  <path d="M0 204 Q150 165 285 204 T560 194 V250 H0Z" fill="#96BBA0"/>
  <path d="M214 250 L271 168 H306 L360 250Z" fill="#F8F4EA"/>
  <g fill="#FCFAF4" stroke="#B5C9B7" stroke-width="2">
    <path d="M70 127h112v64H70zM58 126l68-34 69 34z"/>
    <path d="M344 114h117v70H344zM332 113l70-37 71 37z"/>
    <path d="M204 113h112v73H204zM192 112l68-39 68 39z"/>
  </g>
  <g fill="#5B8D71">
    <path d="M93 147h16v23H93zM139 147h16v23h-16zM366 135h19v24h-19zM422 135h19v24h-19z"/>
    <path d="M228 134h15v20h-15zM278 134h15v20h-15z"/>
  </g>
  <g stroke="#315F49" stroke-width="7" stroke-linecap="round">
    <path d="M42 222V152M504 227v-78M186 225v-47M390 230v-49"/>
  </g>
  <g fill="#397957">
    <circle cx="42" cy="144" r="30"/><circle cx="504" cy="139" r="35"/>
    <circle cx="179" cy="172" r="22"/><circle cx="390" cy="170" r="25"/>
  </g>
  <g fill="#D09B58">
    <circle cx="38" cy="217" r="3"/><circle cx="522" cy="222" r="3"/><circle cx="170" cy="233" r="3"/>
  </g>
</svg></div>"""

@st.cache_data(ttl=15, show_spinner=False)
def _cached_get(path: str, params_key: str, admin: bool, token: str) -> tuple[int, Any]:
    """只读接口的短缓存：15 秒内重复导航不再重复请求。"""
    return _perform_request(
        "GET", path, token if admin else None, {"params": json.loads(params_key)}
    )


def _clear_cache() -> None:
    """数据变更后立即失效只读缓存，避免看到旧数据。"""
    _cached_get.clear()


def _perform_request(
    method: str, path: str, token: str | None, kwargs: dict[str, Any],
) -> tuple[int, Any]:
    """实际发送 HTTP 请求；缓存与直连共用。"""
    headers = dict(kwargs.pop("headers", {}) or {})
    if token:
        headers["X-Admin-Token"] = token
    if headers:
        kwargs["headers"] = headers
    # 问答要等大模型返回（后端最长 60 秒后降级为抽取式），上传/重建索引也较慢，
    # 其余接口 5 秒内应当返回。
    if path == "/api/ask":
        timeout = 90.0
    elif path in ("/api/upload", "/api/ingest"):
        timeout = 60.0
    else:
        timeout = 5.0
    try:
        with httpx.Client(base_url=API_BASE_URL, timeout=timeout, trust_env=config.use_system_proxy(API_BASE_URL)) as client:
            response = client.request(method, path, **kwargs)
            try:
                data: Any = response.json()
            except ValueError:
                data = response.text
            return response.status_code, data
    except httpx.HTTPError as exc:
        return 0, {"detail": f"无法连接后端 {API_BASE_URL}：{exc}"}


def api_request(method: str, path: str, admin: bool = False, **kwargs: Any) -> tuple[int, Any]:
    """调用后端接口并统一处理连接错误。

    Args:
        method: HTTP 方法。
        path: 以 /api 开头的接口路径。
        admin: 是否附带 X-Admin-Token。
        **kwargs: 传给 httpx 的请求参数。

    Returns:
        (状态码, 解析后的 JSON 或文本)；连接失败时状态码为 0。
    """
    token = st.session_state.get("admin_token")
    # 仅对无副作用、无额外请求头参数的 GET 走短缓存，写操作保持实时。
    cacheable = method == "GET" and set(kwargs) <= {"params"}
    if cacheable:
        params = kwargs.get("params") or {}
        return _cached_get(path, json.dumps(params, sort_keys=True, default=str), admin, token or "")
    result = _perform_request(method, path, token if admin else None, kwargs)
    if method != "GET":
        _clear_cache()
    return result


def campus_request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    """校园页面统一复用后端地址、令牌和异常处理。"""
    status, data = api_request(method, path, **kwargs)
    if status == 200 and isinstance(data, dict):
        return data
    if status == 401:
        st.session_state.admin_ok = False
        st.session_state.admin_token = None
        raise RuntimeError(SESSION_EXPIRED)
    detail = data.get("detail", "") if isinstance(data, dict) else data
    raise RuntimeError(f"校园内容请求失败（{status or '连接失败'}）：{detail}")


def render_sources(citations: list[dict[str, Any]]) -> None:
    """按文件归并已通过校验的块，保留正文中的原始编号。"""
    st.markdown(
        '<div class="cg-source-panel"><div class="cg-source-heading">参考出处 '
        '<span class="cg-source-meta">/ SOURCES</span></div>',
        unsafe_allow_html=True,
    )
    groups: dict[str, list[dict[str, Any]]] = {}
    for block in citations:
        key = block.get("doc_id") or block.get("source_url") or block["doc_title"]
        groups.setdefault(key, []).append(block)
    for blocks in groups.values():
        first = blocks[0]
        indices = " ".join(f'[{b["idx"]}]' for b in blocks)
        with st.expander(f'{first["doc_title"]} · {indices}', expanded=True):
            for block in blocks:
                page = f'第 {block["page"]} 页' if block.get("page") else "原文"
                st.markdown(
                    f'<div class="cg-source-meta">[{block["idx"]}] {page} · '
                    f'{html.escape(block.get("section_path", ""))}</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f'<blockquote class="cg-source-block">{html.escape(block["snippet"])}</blockquote>',
                    unsafe_allow_html=True,
                )
            if first.get("source_url"):
                st.caption(first["source_url"])
    st.markdown('</div>', unsafe_allow_html=True)


def _message_from_response(data: dict[str, Any]) -> dict[str, Any]:
    """把 /api/ask 的响应转换成前端回答卡片使用的结构。"""
    return {
        "route": data.get("route", "qa"),
        "msg_id": data.get("msg_id"),
        "matter": data.get("matter"),
        "confidence": data.get("confidence", {"level": "medium", "reason": "后端未返回置信度"}),
        "answer": data.get("answer", ""),
        "steps": data.get("steps", []),
        "checklist": data.get("checklist", []),
        "citations": data.get("citations", []),
        "followups": data.get("followups", []),
        "problems": data.get("problems", []),
        "latency_ms": data.get("latency_ms", 0),
        "mode": "ai",
        "generation_source": data.get("generation_source", "none"),
        "result_status": data.get("result_status"),
        "sections": data.get("sections", []),
        "model_calls": data.get("model_calls", 0),
        "model_attempts": data.get("model_attempts"),
        "planner_source": data.get("planner_source"),
    }


def _save_chat_stream(job: ChatStream, stopped: str | None = None) -> None:
    data = job.final if job.final is not None else job.partial(
        stopped or job.error or "问答连接结束，请重试或使用资料检索。"
    )
    message = _message_from_response(data)
    message["query"] = job.query
    st.session_state.messages.append({"role": "assistant", "content": message})
    st.session_state.pop("chat_stream", None)


def _stop_chat_stream(*, keep_answer: bool) -> None:
    job = st.session_state.pop("chat_stream", None)
    if job is not None:
        job.stop()
        if keep_answer:
            job.poll()
            _save_chat_stream(job, "已停止回答。")


@st.fragment(run_every=0.25)
def render_chat_stream() -> None:
    job: ChatStream | None = st.session_state.get("chat_stream")
    if job is None:
        return
    if job.poll():
        _save_chat_stream(job)
        st.rerun()
    with st.chat_message("assistant"):
        render_assistant_identity()
        st.caption(f"{job.stage} · 已用时 {job.elapsed_ms() // 1000} 秒")
        for part in job.sections.values():
            if part["answer"]:
                st.text(f"{part['topic']}：{part['answer']}")
        if job.citations:
            render_sources([job.citations[i] for i in sorted(job.citations)])
        controls = st.columns(2)
        if controls[0].button("停止回答", key="stop_chat_stream"):
            _stop_chat_stream(keep_answer=True)
            st.rerun()
        if controls[1].button("改用资料检索", key="switch_chat_stream"):
            _stop_chat_stream(keep_answer=True)
            repeat_question(job.query, "search")
            st.rerun()


def run_pending_question(query: str, mode: str) -> None:
    if mode == "ai":
        st.session_state.chat_stream = ChatStream(
            API_BASE_URL, query, chat_context(st.session_state.messages),
        )
        return
    status, result = api_request("POST", "/api/search", json={"query": query})
    message = {"mode": mode, "query": query}
    if status == 200 and isinstance(result, dict):
        message["chunks"] = result["chunks"]
    else:
        message["error"] = "资料检索失败，请稍后重试。"
    st.session_state.messages.append({"role": "assistant", "content": message})
    st.rerun()


def submit_question(query: str, mode: str | None = None) -> None:
    """记录用户问题并排队流式作答。"""
    query = query.strip()
    if not query:
        return
    if len(query) > 500:
        st.warning("每次最多输入 500 个字符，请分批提问。")
        return
    _stop_chat_stream(keep_answer=True)
    mode = mode or st.session_state.chat_mode
    st.session_state.messages.append({"role": "user", "content": query, "mode": mode})
    st.session_state.pending_query = (query, mode)


def repeat_question(query: str, mode: str) -> None:
    st.session_state.mode_choice = mode
    submit_question(query, mode)


def render_topbar(page: str) -> None:
    """渲染纸张式面包屑和真实页面状态标记。"""
    st.markdown(
        f"""<div class="cg-topbar">
        <div class="cg-crumb">校园百事通 / <b>{page}</b></div>
        <div class="cg-topbar-status">桂林电子科技大学</div>
        </div>""",
        unsafe_allow_html=True,
    )


def render_page_head(kicker: str, title: str, description: str = "") -> None:
    """使用印章色眉题、宋体标题和短说明建立页面层级。"""
    st.markdown(
        f'<div class="cg-page-kicker">{html.escape(kicker)}</div>'
        f'<div class="cg-page-title">{html.escape(title)}</div>'
        + (f'<div class="cg-page-desc">{html.escape(description)}</div>' if description else ""),
        unsafe_allow_html=True,
    )


def render_assistant_identity() -> None:
    """回答卡片的品牌头，流式与历史回放共用。"""
    st.markdown(
        """<div class="cg-assistant-head">
        <div class="cg-assistant-seal">百</div>
        <div><div class="cg-assistant-name">校园百事通</div>
        <div class="cg-assistant-sub">依据已收录资料回答，标注可核实出处</div></div>
        </div>""",
        unsafe_allow_html=True,
    )


def render_answer_meta(message: dict[str, Any]) -> None:
    """置信度、路由与耗时。"""
    conf = message.get("confidence") or {}
    level = conf.get("level", "medium")
    level_label = {"high": "依据充分", "medium": "依据部分", "low": "没有把握"}.get(level, "依据部分")
    route_label = {"qa": "知识问答", "procedure": "办事流程", "chitchat": "闲聊", "invalid": "不处理"}.get(
        message.get("route", "qa"), "知识问答"
    )
    matter = message.get("matter")
    matter_name = matter.get("name") if isinstance(matter, dict) else None
    head = f"办事 · {matter_name}" if matter_name else route_label
    latency = message.get("latency_ms") or 0
    st.markdown(
        f"""<div class="cg-meta"><span class="cg-badge {html.escape(level)}">{html.escape(level_label)}</span>
        <span>{html.escape(head)}</span><span class="cg-muted">· {int(latency)} ms</span></div>""",
        unsafe_allow_html=True,
    )


def render_answer(message: dict[str, Any], msg_idx: int, include_answer: bool = True) -> None:
    """渲染一张档案式回答卡片：品牌头、正文、状态，右栏为出处。"""
    render_assistant_identity()
    source = message.get("generation_source")
    label = {"llm": "DeepSeek 生成", "extractive": "本地原文抽取", "direct": "模型直答"}.get(source, "系统提示")
    if message.get("planner_source") == "llm":
        label = "模型拆题 · " + label
    attempts = message.get("model_attempts")
    requests = f" · 上游请求 {attempts} 次" if attempts is not None else ""
    st.caption(f"{label} · 模型调用 {message.get('model_calls', 0)} 次{requests}")
    citations = message.get("citations") or []
    columns = st.columns([1.62, 1] if citations else [1], gap="large")
    with columns[0]:
        if message.get("result_status") in ("unavailable", "interrupted"):
            st.warning(message["confidence"]["reason"])
            st.button("重新尝试", key=f"retry_{msg_idx}", on_click=repeat_question,
                      args=(message["query"], "ai"))
        if message.get("sections"):
            render_sections(message["sections"], msg_idx, api_request)
        elif include_answer:
            st.text(message.get("answer", ""))
        render_answer_meta(message)

        steps = message.get("steps") or []
        if steps:
            st.markdown('<div class="cg-section">办理步骤 / STEPS</div>', unsafe_allow_html=True)
            for i, step in enumerate(steps, 1):
                st.markdown(f"**{i:02d}**　{step}")

        checklist = message.get("checklist") or []
        if checklist:
            st.markdown('<div class="cg-section">材料清单 / CHECKLIST</div>', unsafe_allow_html=True)
            for j, item in enumerate(checklist):
                name = item.get("item", "") if isinstance(item, dict) else str(item)
                where = item.get("where", "") if isinstance(item, dict) else ""
                done = bool(item.get("done", False)) if isinstance(item, dict) else False
                c1, c2 = st.columns([0.42, 0.58])
                with c1:
                    st.checkbox(name, value=done, key=f"chk_{msg_idx}_{j}")
                with c2:
                    if where:
                        st.caption(where)

        problems = message.get("problems") or []
        if problems:
            reasons = [
                str(p.get("reason", p)) if isinstance(p, dict) else str(p)
                for p in problems[:3]
            ]
            st.warning("引用校验发现：" + "；".join(reasons))

        followups = message.get("followups") or []
        if followups:
            st.markdown('<div class="cg-section">你可以接着问 / FOLLOW UP</div>', unsafe_allow_html=True)
            for j, question in enumerate(followups):
                st.button(question, key=f"fu_{msg_idx}_{j}", width="stretch",
                          on_click=repeat_question, args=(question, "ai"))

        msg_id = message.get("msg_id")
        if msg_id:
            st.caption("这条回答对你有帮助吗？")
            vote_cols = st.columns([1, 1, 5])
            feedback_key = f"feedback_{msg_id}"
            if vote_cols[0].button("有帮助", key=f"up_{msg_id}"):
                status, result = api_request("POST", "/api/feedback", json={"msg_id": msg_id, "rating": "up"})
                st.session_state[feedback_key] = "已收到反馈" if status == 200 else f"提交失败：{result}"
            if vote_cols[1].button("没帮助", key=f"down_{msg_id}"):
                st.session_state[f"feedback_comment_for_{msg_id}"] = True
            if st.session_state.get(f"feedback_comment_for_{msg_id}"):
                comment = st.text_input("可选：告诉我们哪里需要改进", key=f"comment_{msg_id}", max_chars=1000)
                if st.button("提交反馈", key=f"send_feedback_{msg_id}"):
                    status, result = api_request(
                        "POST", "/api/feedback", json={"msg_id": msg_id, "rating": "down", "comment": comment}
                    )
                    st.session_state[feedback_key] = "已收到反馈" if status == 200 else f"提交失败：{result}"
                    st.session_state[f"feedback_comment_for_{msg_id}"] = False
            if st.session_state.get(feedback_key):
                st.caption(st.session_state[feedback_key])
    if citations:
        with columns[1]:
            render_sources(citations)


def render_chat() -> None:
    """渲染对话页。"""
    render_topbar("对话")
    render_mode_selector()
    if not st.session_state.messages:
        hero_left, hero_right = st.columns([1.35, .75], gap="large")
        with hero_left:
            st.markdown(
                """<div class="cg-page-kicker">GUET NANNING · CAMPUS GUIDE</div>
                <div class="cg-page-title" style="font-size:42px;margin-top:15px">校园里的事，<br>问个明白。</div>
                <div class="cg-page-desc" style="margin-top:13px">一份回答，一份依据。<br>报销、补卡、缓考，都可以直接问。</div>""",
                unsafe_allow_html=True,
            )
        with hero_right:
            st.markdown(CAMPUS_ILLUSTRATION, unsafe_allow_html=True)
        prompt = st.chat_input("想问什么校园事务？", max_chars=500, key="chat_input")
        if prompt:
            submit_question(prompt)
            st.rerun()
        st.markdown(
            '<div class="cg-section">常见问题 / QUICK QUESTIONS</div>', unsafe_allow_html=True,
        )
        with st.container(key="suggest"):
            for i, (topic, desc, question) in enumerate(SUGGESTIONS):
                c1, c2, c3 = st.columns([.55, 1.25, 7.2], gap="small")
                c1.caption(f"0{i + 1}")
                c2.markdown(f"**{topic}**")
                if c3.button(question, key=f"sug_{i}", width="stretch"):
                    submit_question(question)
                    st.rerun()
        st.markdown(
            '<div class="cg-source-meta">只依据已收录资料回答 · 每个有效来源均可展开查看</div>',
            unsafe_allow_html=True,
        )
        return

    for idx, message in enumerate(st.session_state.messages):
        if message["role"] == "user":
            st.markdown(
                f'<div class="cg-user-msg">{html.escape(message["content"])}</div>',
                unsafe_allow_html=True,
            )
        else:
            with st.chat_message("assistant"):
                result = message["content"]
                if result.get("mode") == "search":
                    render_search_results(result)
                    other = "ai"
                else:
                    render_answer(result, idx)
                    other = "search"
                if result.get("query"):
                    st.button(f"使用{MODES[other]}查看原问题", key=f"compare_{idx}",
                              on_click=repeat_question, args=(result["query"], other))

    pending = st.session_state.pop("pending_query", None)
    if pending:
        run_pending_question(*pending)

    busy = st.session_state.get("chat_stream") is not None
    if busy:
        render_chat_stream()
    prompt = st.chat_input("继续提问……", max_chars=500, key="chat_input", disabled=busy)
    if prompt:
        submit_question(prompt)
        st.rerun()


def _submit_sop_step(value: str) -> None:
    """向后端提交当前槽位答案并保存状态。"""
    state = st.session_state.get("guide_state")
    if not state:
        return
    status, data = api_request(
        "POST",
        f"/api/sop/{state['session_id']}/step",
        json={"session_id": state["session_id"], "value": value},
    )
    if status == 200 and isinstance(data, dict):
        st.session_state.guide_state = data
    else:
        detail = data.get("detail") if isinstance(data, dict) else data
        st.session_state.guide_error = str(detail)


def render_guide() -> None:
    """渲染分栏进度、当前问题与完成清单。"""
    render_topbar("办事向导")
    state = st.session_state.get("guide_state")
    if not state or state.get("status") == "cancelled":
        render_matter_grid(api_request)
        return

    if state.get("status") == "active":
        head, action = st.columns([6, 1.5])
        with head:
            st.markdown('<div class="cg-page-kicker">TRAVEL / SOP · 进行中</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="cg-page-title">{html.escape(state["matter_name"])}</div>', unsafe_allow_html=True)
        if action.button("取消办理", key="sop_cancel_top"):
            api_request("POST", f"/api/sop/{state['session_id']}/cancel")
            st.session_state.guide_state = None
            st.rerun()
        progress, content = st.columns([.88, 2.12], gap="large")
        with progress.container(border=True):
            total = len(state.get("slots", {})) + len(state.get("missing_slots", []))
            done = len(state.get("slots", {}))
            st.markdown("**办理进度 / PROGRESS**")
            st.metric("当前进度", f"{min(done + 1, max(total, 1))} / {max(total, 1)}")
            slots = state.get("slots", {})
            missing = state.get("missing_slots", [])
            for key, value in slots.items():
                st.markdown(f"✓ **{key}**")
                st.caption(value)
            for key in missing:
                st.markdown(f"○ {key}")
            st.divider()
            st.caption("已收集信息仅用于本次办理会话。")
        with content.container(border=True):
            st.markdown('<div class="cg-page-kicker">当前问题 / CURRENT STEP</div>', unsafe_allow_html=True)
            st.markdown(f"### {state.get('ask') or '请继续提供信息。'}")
            st.caption("只填写办理必需的信息；如不确定，可以按步骤回退。")
            answer = st.text_input("你的回答", key=f"sop_answer_{state['session_id']}_{state.get('current_slot')}")
            c1, c2, c3 = st.columns([1.5, 1, 1])
            if c1.button("提交回答", type="primary", disabled=not answer.strip(), width="stretch"):
                _submit_sop_step(answer)
                st.rerun()
            if c2.button("上一步", disabled=not state.get("slots"), width="stretch"):
                _submit_sop_step("上一步")
                st.rerun()
            if c3.button("重来", disabled=not state.get("slots"), width="stretch"):
                _submit_sop_step("重来")
                st.rerun()
            st.warning(state["draft_notice"])
        error = st.session_state.pop("guide_error", None)
        if error:
            st.error(error)
        return

    st.markdown('<div class="cg-page-kicker">SOP · COMPLETE</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="cg-page-title">{html.escape(state["matter_name"])} · 办理清单</div>', unsafe_allow_html=True)
    st.success("信息已收集完成，请核对下面的步骤和清单。")
    st.warning(state["draft_notice"])
    left, right = st.columns([1, 1], gap="large")
    with left.container(border=True):
        st.markdown('<div class="cg-section">办理步骤 / STEPS</div>', unsafe_allow_html=True)
        for index, step in enumerate(state.get("steps", []), 1):
            st.markdown(f"**{index:02d}**　{step}")
        st.caption(f"办理地点：{state.get('office') or '资料未提供'}")
        st.caption(f"办理时限：{state.get('deadline') or '资料未提供'}")
    with right.container(border=True):
        st.markdown('<div class="cg-section">材料清单 / CHECKLIST</div>', unsafe_allow_html=True)
        for index, item in enumerate(state.get("checklist", [])):
            c1, c2 = st.columns([.5, .5])
            c1.checkbox(item["item"], key=f"guide_{state['session_id']}_{index}")
            c2.caption(item["where"])
    export = [state["matter_name"], state["draft_notice"], "", "办理步骤："]
    export.extend(f"{i}. {step}" for i, step in enumerate(state.get("steps", []), 1))
    export += ["", "材料清单："]
    export.extend(f"- [ ] {item['item']}：{item['where']}" for item in state.get("checklist", []))
    done_actions, _ = st.columns([1.2, 4])
    done_actions.download_button("导出清单", "\n".join(export), file_name=f"{state['matter_id']}-清单.txt", mime="text/plain", width="stretch")
    if st.button("返回事项列表"):
        st.session_state.guide_state = None
        st.rerun()


def render_admin_overview() -> None:
    """管理后台 · 概览：知识库规模、模型状态与后端健康。"""
    render_page_head(
        "ADMIN · OVERVIEW", "运行概览",
        "知识库、服务与检索链路的当前状态；这里的数值均来自本地实际运行环境。",
    )
    health_status, health = api_request("GET", "/api/health")
    stats_status, stats = api_request("GET", "/api/stats")
    cols = st.columns(4)
    if stats_status == 200 and isinstance(stats, dict):
        latency = stats.get("avg_latency_ms")
        cols[0].metric("有效文档", stats.get("docs", "—"), help="知识库当前收录的文档数")
        cols[1].metric("知识块", stats.get("chunks", "—"), help="切块后进入索引的块数")
        cols[2].metric("平均响应", f"{latency} ms" if latency else "—", help="近期问答的平均耗时")
        cols[3].metric("对话模型", "DeepSeek" if stats.get("llm") else "抽取模式")
    else:
        for col, label in zip(cols, ("有效文档", "知识块", "平均响应", "对话模型")):
            col.metric(label, "—")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="cg-section">后端健康</div>', unsafe_allow_html=True)
        if health_status == 200:
            st.success(f"正常：{health}")
        else:
            st.error(f"不可用：{health_status or '连接失败'} {health}")
    with c2:
        st.markdown('<div class="cg-section">运行统计</div>', unsafe_allow_html=True)
        if stats_status == 200:
            st.json(stats)
        elif stats_status == 501:
            st.info("后端统计接口尚未实现（501）。")
        else:
            st.error(f"不可用：{stats_status or '连接失败'} {stats}")

    st.markdown('<div class="cg-section">环境</div>', unsafe_allow_html=True)
    st.code(
        f"API_BASE_URL={API_BASE_URL}\nPython={platform.python_version()}",
        language="text",
    )


def render_admin_kb() -> None:
    """管理后台 · 知识库管理：上传、元数据、重建、文档与切块。"""
    render_page_head(
        "ADMIN · KNOWLEDGE BASE", "知识库管理",
        "上传资料后补充发布部门与生效日期；入库任务会在后台异步完成。",
    )
    st.markdown('<div class="cg-section">上传资料</div>', unsafe_allow_html=True)
    st.caption("支持 .pdf / .docx / .txt / .md；部门与生效日期必填，标题留空自动提取。")
    uploaded = st.file_uploader(
        "选择文件", type=["pdf", "docx", "txt", "md"], label_visibility="collapsed"
    )
    c1, c2 = st.columns(2)
    with c1:
        dept = st.text_input("发布部门 *", key="upload_dept")
        title = st.text_input("文档标题（可选）", key="upload_title")
    with c2:
        effective_date = st.text_input("生效日期 *（YYYY-MM-DD）", key="upload_date")
        audience = st.text_input("适用人群（可选，逗号分隔）", key="upload_audience")
    source_url = st.text_input("来源链接（可选）", key="upload_source")

    can_upload = uploaded is not None and bool(dept.strip()) and bool(effective_date.strip())
    if st.button("上传并入库", width="stretch", disabled=not can_upload):
        files = {
            "file": (
                uploaded.name,
                uploaded.getvalue(),
                uploaded.type or "application/octet-stream",
            )
        }
        form = {
            "dept": dept.strip(),
            "effective_date": effective_date.strip(),
        }
        if title.strip():
            form["title"] = title.strip()
        if audience.strip():
            form["audience"] = audience.strip()
        if source_url.strip():
            form["source_url"] = source_url.strip()
        status, data = api_request("POST", "/api/upload", admin=True, files=files, data=form)
        if status == 200 and isinstance(data, dict):
            st.success(f"已创建入库任务：{data.get('task_id')}，请到“入库任务”查看进度。")
        elif status == 401:
            st.error(SESSION_EXPIRED)
        elif status == 503:
            st.error("后端未配置 ADMIN_PASSWORD。")
        else:
            st.error(f"上传失败：{status} {data}")

    if st.button("全量重新入库", width="stretch"):
        status, data = api_request("POST", "/api/ingest", admin=True, json={"mode": "full"})
        if status == 200 and isinstance(data, dict):
            st.success(f"重建完成：{data.get('docs', '?')} 篇 / {data.get('chunks', '?')} 块")
            st.rerun()
        elif status == 401:
            st.error(SESSION_EXPIRED)
        else:
            st.error(f"入库失败：{status} {data}")

    st.code("data/raw → parse → clean → chunk → Chroma + BM25", language="text")
    status, data = api_request("GET", "/api/docs")
    st.markdown('<div class="cg-section">知识库 · 文档</div>', unsafe_allow_html=True)
    if status != 200 or not isinstance(data, dict):
        st.error(f"无法获取文档列表：{status} {data}")
        return
    docs = data.get("docs", [])
    if not docs:
        st.info("知识库为空。上传文件后等待入库任务完成。")
        return

    display = [
        {**doc, "audience": "、".join(doc.get("audience") or [])}
        for doc in docs
    ]
    st.dataframe(display, width="stretch", hide_index=True)

    options = {f"{doc.get('title', '')}（{doc.get('doc_id', '')}）": doc for doc in docs}
    choice = st.selectbox("选择文档进行操作", list(options))
    selected = options[choice]
    doc_id = selected.get("doc_id", "")

    if st.button("查看切块"):
        chunk_status, chunk_data = api_request(
            "GET", f"/api/docs/{doc_id}/chunks", admin=True
        )
        if chunk_status == 200 and isinstance(chunk_data, dict):
            st.session_state.preview_doc = doc_id
            st.session_state.preview_chunks = chunk_data.get("chunks", [])
        elif chunk_status == 401:
            st.error(SESSION_EXPIRED)
        else:
            st.error(f"获取切块失败：{chunk_status} {chunk_data}")

    if st.session_state.get("preview_doc") == doc_id:
        chunks = st.session_state.get("preview_chunks", [])
        st.caption(f"共 {len(chunks)} 块")
        for chunk in chunks:
            label = f"{chunk.get('chunk_id')} · {chunk.get('section_path') or '正文'} · {chunk.get('status', '有效')}"
            with st.expander(label):
                st.write(chunk.get("text", ""))

    confirm = st.checkbox(
        "我确认禁用该文档（不会物理删除原文）", key=f"confirm_disable_{doc_id}"
    )
    if st.button("禁用文档", disabled=not confirm):
        disable_status, disable_data = api_request(
            "POST", f"/api/docs/{doc_id}/disable", admin=True
        )
        if disable_status == 200:
            st.success("文档已标记为已失效，并已从检索中排除。")
            st.rerun()
        elif disable_status == 401:
            st.error(SESSION_EXPIRED)
        else:
            st.error(f"禁用失败：{disable_status} {disable_data}")


def render_admin_tasks() -> None:
    """管理后台 · 入库任务。"""
    render_page_head(
        "ADMIN · INGEST JOBS", "入库任务",
        "查看每份资料的处理进度、结果和耗时。",
    )
    st.markdown('<div class="cg-section">任务列表 / JOBS</div>', unsafe_allow_html=True)
    if st.button("刷新任务", key="tasks_refresh"):
        _clear_cache()
        st.rerun()
    status, data = api_request("GET", "/api/admin/tasks", admin=True)
    if status == 200 and isinstance(data, dict):
        tasks = data.get("tasks", [])
        if tasks:
            st.dataframe(
                [
                    {
                        "文件": task.get("file") or "—",
                        "标题": task.get("title") or "—",
                        "状态": task.get("status") or "—",
                        "进度": int(task.get("progress") or 0),
                        "创建时间": task.get("created_at") or "—",
                        "完成时间": task.get("finished_at") or "—",
                        "说明": task.get("message") or "",
                    }
                    for task in tasks
                ],
                width="stretch",
                hide_index=True,
                column_config={
                    "进度": st.column_config.ProgressColumn(
                        "进度", min_value=0, max_value=100, format="%d%%"
                    ),
                },
            )
        else:
            st.info("还没有入库任务。上传文档后这里会显示解析与建索引进度。")
    elif status == 401:
        st.warning(SESSION_EXPIRED)
    else:
        st.error(f"无法获取任务：{status} {data}")


def _notice_form_fields(prefix: str, notice: dict[str, Any] | None, doc_options: dict[str, str]) -> dict[str, Any]:
    """渲染发布/编辑通知的表单控件，返回用户填写的值（需在 st.form 内调用）。"""
    notice = notice or {}
    title = st.text_input("标题（60 字内）", value=notice.get("title", ""), key=f"{prefix}_title")
    content = st.text_area("正文", value=notice.get("content", ""), height=120, key=f"{prefix}_content")
    cols = st.columns(2)
    dept = cols[0].text_input("发布部门", value=notice.get("dept") or "", key=f"{prefix}_dept")
    current = notice.get("category", "其他")
    category = cols[1].selectbox(
        "分类",
        NOTICE_CATEGORIES,
        index=NOTICE_CATEGORIES.index(current) if current in NOTICE_CATEGORIES else len(NOTICE_CATEGORIES) - 1,
        key=f"{prefix}_category",
    )
    cols = st.columns(3)
    pinned = cols[0].checkbox("置顶", value=bool(notice.get("pinned")), key=f"{prefix}_pinned")
    has_expiry = cols[1].checkbox(
        "设置截止日期", value=bool(notice.get("expires_at")), key=f"{prefix}_has_expiry"
    )
    default_date = date.today() + timedelta(days=30)
    if notice.get("expires_at"):
        try:
            default_date = date.fromisoformat(notice["expires_at"])
        except ValueError:
            pass
    expiry = cols[2].date_input("截止日期", value=default_date, key=f"{prefix}_expiry")
    labels = ["不关联"] + list(doc_options.keys())
    current_doc = next((label for label, doc_id in doc_options.items() if doc_id == notice.get("doc_id")), "不关联")
    doc_label = st.selectbox(
        "关联知识库文档", labels, index=labels.index(current_doc), key=f"{prefix}_doc"
    )
    link = st.text_input("原文链接（可选）", value=notice.get("link") or "", key=f"{prefix}_link")
    return {
        "title": title,
        "content": content,
        "dept": dept,
        "category": category,
        "pinned": pinned,
        "expires_at": expiry.isoformat() if has_expiry else "",
        "doc_id": doc_options.get(doc_label, ""),
        "link": link,
    }


def render_admin_notices() -> None:
    """管理后台 · 通知管理：发布、编辑、上线/下线、置顶、删除。"""
    render_page_head(
        "ADMIN · NOTICES", "通知管理",
        "发布校务通知，设置分类、置顶与截止日期；过期通知会自动从前台隐藏。",
    )
    doc_status, doc_data = api_request("GET", "/api/docs")
    doc_options: dict[str, str] = {}
    if doc_status == 200 and isinstance(doc_data, dict):
        for doc in doc_data.get("docs", []):
            doc_options[f"{doc['title']}（{doc.get('status', '有效')}）"] = doc["doc_id"]

    st.markdown('<div class="cg-section">发布通知</div>', unsafe_allow_html=True)
    with st.form("notice_create_form", clear_on_submit=True):
        values = _notice_form_fields("create", None, doc_options)
        submitted = st.form_submit_button("发布", type="primary")
    if submitted:
        payload = {key: value for key, value in values.items() if value not in ("", None)}
        payload["pinned"] = values["pinned"]
        status, data = api_request("POST", "/api/admin/notices", admin=True, json=payload)
        if status == 200:
            st.success("通知已发布")
            st.rerun()
        else:
            detail = data.get("detail") if isinstance(data, dict) else data
            st.error(f"发布失败：{status} {detail}")

    st.markdown('<div class="cg-section">全部通知</div>', unsafe_allow_html=True)
    status, data = api_request("GET", "/api/admin/notices", admin=True)
    if status == 401:
        st.warning(SESSION_EXPIRED)
        return
    if status != 200 or not isinstance(data, dict):
        st.error(f"无法获取通知：{status} {data}")
        return
    notices = data.get("notices", [])
    if not notices:
        st.info("还没有通知。上传文档会自动生成通知，也可以在上方手动发布。")
        return

    for notice in notices:
        notice_id = notice["notice_id"]
        pin_tag = "置顶 · " if notice.get("pinned") else ""
        header = f"[{notice['state']}] {pin_tag}{notice['category']} · {notice['title']}"
        with st.expander(header):
            st.markdown(notice["content"])
            meta = [
                f"来源：{notice['source']}",
                f"部门：{notice.get('dept') or '—'}",
                f"发布：{notice['publish_at']}",
                f"截止：{notice.get('expires_at') or '长期有效'}",
            ]
            if notice.get("doc_title"):
                meta.append(f"关联文档：《{notice['doc_title']}》")
            st.caption(" ｜ ".join(meta))

            cols = st.columns(4)
            offline = notice["state"] == "上线"
            if cols[0].button("下线" if offline else "重新上线", key=f"nt_toggle_{notice_id}", width="stretch"):
                result, _ = api_request(
                    "PUT",
                    f"/api/admin/notices/{notice_id}",
                    admin=True,
                    json={"status": "已下线" if offline else "上线"},
                )
                if result == 200:
                    st.rerun()
                else:
                    st.error("操作失败")
            if cols[1].button(
                "取消置顶" if notice.get("pinned") else "置顶", key=f"nt_pin_{notice_id}", width="stretch"
            ):
                result, _ = api_request(
                    "PUT",
                    f"/api/admin/notices/{notice_id}",
                    admin=True,
                    json={"pinned": not notice.get("pinned")},
                )
                if result == 200:
                    st.rerun()
                else:
                    st.error("操作失败")
            confirm = cols[3].checkbox("确认删除", key=f"nt_confirm_{notice_id}")
            if cols[2].button("删除", key=f"nt_delete_{notice_id}", width="stretch", disabled=not confirm):
                result, _ = api_request("DELETE", f"/api/admin/notices/{notice_id}", admin=True)
                if result == 200:
                    st.rerun()
                else:
                    st.error("删除失败")

            with st.form(f"notice_edit_{notice_id}"):
                st.markdown("**编辑**")
                edited = _notice_form_fields(f"edit_{notice_id}", notice, doc_options)
                if st.form_submit_button("保存修改"):
                    result, detail = api_request(
                        "PUT", f"/api/admin/notices/{notice_id}", admin=True, json=edited
                    )
                    if result == 200:
                        st.success("已保存")
                        st.rerun()
                    else:
                        message = detail.get("detail") if isinstance(detail, dict) else detail
                        st.error(f"保存失败：{result} {message}")


def render_admin_eval() -> None:
    """管理后台 · 评测看板：按批次切换四个指标、三组对照与消融实验。"""
    render_page_head(
        "ADMIN · EVALUATION", "评测看板",
        "题库与知识库规模、检索消融对照与引用校验通过率。",
    )
    status, data = api_request("GET", "/api/eval/summary")
    if status != 200 or not isinstance(data, dict):
        st.error(f"无法读取评测汇总：{status} {data}")
        return

    runs = data.get("available_runs") or []
    current = data.get("run_id")
    if len(runs) > 1:
        choice = st.selectbox(
            "评测批次",
            runs,
            index=runs.index(current) if current in runs else 0,
            format_func=lambda run: f"{_run_label(run)}",
            key="eval_run_select",
            help="按运行开始时间排列，默认展示最新一批。",
        )
        if choice != current:
            status, data = api_request("GET", "/api/eval/summary", params={"run": choice})
            if status != 200 or not isinstance(data, dict):
                st.error(f"无法读取该批次：{status} {data}")
                return
    elif current:
        st.caption(f"当前批次：{_run_label(current)}")

    if not data.get("available"):
        st.info("还没有评测结果。运行下面命令后会在这里显示指标：")
        st.code(
            ".venv\\Scripts\\python.exe -m eval.run_eval --api-base http://127.0.0.1:8000",
            language="bat",
        )
        st.caption("评测集基于 3 篇示例文档，属于基线评测；正式资料到位后需重新出题。")
        return

    st.markdown('<div class="cg-section">本批概览 / SUMMARY</div>', unsafe_allow_html=True)
    meta = data.get("run_meta") or {}
    st.caption(
        f"生成于 {data.get('generated_at')}｜{data.get('total_questions')} 题｜"
        f"知识库 {meta.get('docs', '—')} 篇 / {meta.get('chunks', '—')} 块｜"
        f"模型 {meta.get('model') or '—'}｜耗时 {meta.get('duration_seconds', '—')} 秒"
    )

    def _group_table(title: str, group: list[dict[str, Any]]) -> None:
        if not group:
            return
        st.markdown(f'<div class="cg-section">{title}</div>', unsafe_allow_html=True)
        rows = [
            {
                "组别": item["label"],
                "题数": item["questions"],
                "答案正确率": round(float(item.get("answer_correct_rate") or 0) * 100, 2) if item.get("answer_questions") else None,
                "出处命中率": round(float(item.get("cite_hit_rate") or 0) * 100, 2),
                "拒答正确率": round(float(item.get("refuse_correct_rate") or 0) * 100, 2) if item.get("refuse_questions") else None,
                "引用校验通过率": (
                    round(float(item["citation_pass_rate"]) * 100, 2)
                    if item.get("citation_pass_rate") is not None else None
                ),
                "平均延迟（ms）": item["avg_latency_ms"],
                "p95延迟": f"{item.get('p95_latency_ms', 0)} ms",
                "请求错误": item.get("request_errors", 0),
                "降级回答": item.get("degraded_answers", 0),
            }
            for item in group
        ]
        st.dataframe(
            rows, width="stretch", hide_index=True,
            column_config={
                name: st.column_config.ProgressColumn(
                    name, min_value=0, max_value=100, format="%.2f%%"
                )
                for name in ("答案正确率", "出处命中率", "拒答正确率", "引用校验通过率")
            },
        )

    compare_rag = data.get("compare_rag") or []
    full = next((item for item in compare_rag if item["mode"] == ""), None)
    cols = st.columns(4)
    if full:
        cols[0].metric("答案正确率", f"{full['answer_correct_rate']:.1%}" if full.get("answer_questions") else "—")
        cols[1].metric("出处命中率", f"{full['cite_hit_rate']:.1%}")
        cols[2].metric("拒答正确率", f"{full['refuse_correct_rate']:.1%}" if full.get("refuse_questions") else "—")
        cols[3].metric("平均延迟", f"{full['avg_latency_ms']} ms")
    _group_table("三组对照：有检索 / 无检索 / 无引用要求", compare_rag)
    _group_table("三组对照：混合召回 / 仅BM25 / 仅向量", data.get("compare_recall") or [])
    _group_table("消融实验", data.get("ablation") or [])
    run_id = data.get("run_id")
    detail = f"eval/results/{run_id}/per_question.csv" if run_id else "eval/results/per_question.csv"
    st.caption(
        "答案达标需覆盖题库人工标注的全部原子要点；无引用要求组不计算引用校验通过率。"
        f"请求错误与成功响应中的抽取式降级分开统计。本批逐题明细见 {detail}。"
    )


def _format_size(size: int) -> str:
    """把字节数格式化为易读大小。"""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _run_label(run_id: str) -> str:
    """把 20261213_012219 显示为 2026-12-13 01:22:19，格式异常时原样返回。"""
    try:
        day, clock = run_id.split("_", 1)
        if len(day) != 8 or len(clock) != 6:
            return run_id
        return f"{day[:4]}-{day[4:6]}-{day[6:]} {clock[:2]}:{clock[2:4]}:{clock[4:]}"
    except ValueError:
        return run_id


def render_admin_logs() -> None:
    """管理后台 · 日志管理：查看、筛选、搜索与删除按日日志。"""
    render_page_head(
        "ADMIN · LOGS", "日志管理",
        "按日期、级别和关键词定位运行记录；日志文件按保留期限自动清理。",
    )
    st.markdown('<div class="cg-section">日志管理</div>', unsafe_allow_html=True)
    notice = st.session_state.pop("log_notice", None)
    if notice:
        st.success(notice)

    status, data = api_request("GET", "/api/admin/logs", admin=True)
    if status == 401:
        st.warning(SESSION_EXPIRED)
        return
    if status != 200 or not isinstance(data, dict):
        st.error(f"无法读取日志：{status} {data}")
        return

    files = data.get("files") or []
    cols = st.columns(4)
    cols[0].metric("文件数", data.get("file_count", 0))
    cols[1].metric("总占用", _format_size(data.get("total_size_bytes", 0)))
    cols[2].metric("保留天数", data.get("retention_days", 0))
    cols[3].metric("最近文件", files[0]["date"] if files else "—")
    st.caption(f"日志目录：{data.get('directory')}")
    if st.button("刷新", key="logs_refresh"):
        _clear_cache()
        st.rerun()
    if not files:
        st.info("还没有日志文件。")
        return

    labels = [f"{item['date']}（{item['lines']} 条 · {_format_size(item['size_bytes'])}）" for item in files]
    choice = st.selectbox("选择日志文件", labels, key="logs_file")
    selected = files[labels.index(choice)]

    c1, c2, c3, c4 = st.columns([0.8, 1.2, 1.2, 1.6])
    limit = c1.selectbox("显示行数", [100, 200, 500, 1000], index=1, key="logs_limit")
    levels = c2.multiselect("级别", ["DEBUG", "INFO", "WARNING", "ERROR"], default=[], key="logs_level")
    event = c3.text_input("事件", placeholder="如 request", key="logs_event")
    keyword = c4.text_input("关键词", placeholder="在整行中搜索", key="logs_keyword")

    params: dict[str, Any] = {"limit": limit}
    if levels:
        params["level"] = ",".join(levels)
    if event.strip():
        params["event"] = event.strip()
    if keyword.strip():
        params["keyword"] = keyword.strip()
    content_status, content = api_request(
        "GET", f"/api/admin/logs/{selected['name']}", admin=True, params=params
    )
    if content_status != 200 or not isinstance(content, dict):
        st.error(f"无法读取日志内容：{content_status} {content}")
        return
    rows = []
    for entry in content.get("entries", []):
        detail = json.dumps(entry.get("fields") or {}, ensure_ascii=False)
        rows.append({
            "时间": entry.get("ts", ""),
            "级别": entry.get("level", ""),
            "事件": entry.get("event", ""),
            "详情": detail if len(detail) <= 300 else detail[:297] + "…",
        })
    if rows:
        st.dataframe(rows, width="stretch", hide_index=True)
    else:
        st.info("当前筛选条件下没有日志。")
    st.caption(f"在最近 {content.get('scanned', 0)} 行中匹配 {content.get('returned', 0)} 条。")

    with st.expander("删除日志"):
        st.markdown(f"**删除 {selected['name']}**")
        confirm = st.checkbox(f"确认删除 {selected['name']}", key=f"log_del_{selected['name']}")
        if st.button("删除该文件", disabled=not confirm, key=f"log_del_btn_{selected['name']}"):
            result, detail = api_request("DELETE", f"/api/admin/logs/{selected['name']}", admin=True)
            if result == 200:
                st.session_state.log_notice = f"已删除 {selected['name']}"
                st.rerun()
            else:
                st.error(f"删除失败：{result} {detail}")
        st.divider()
        st.markdown("**清空全部日志**")
        confirm_all = st.checkbox("确认清空全部日志（不可恢复）", key="log_clear_confirm")
        if st.button("清空全部", disabled=not confirm_all, key="log_clear_btn"):
            result, detail = api_request("DELETE", "/api/admin/logs", admin=True)
            if result == 200 and isinstance(detail, dict):
                st.session_state.log_notice = f"已删除 {detail.get('deleted', 0)} 个日志文件"
                st.rerun()
            else:
                st.error(f"清空失败：{result} {detail}")


def render_admin() -> None:
    """渲染管理后台外壳：登录门禁与模块分发。"""
    admin_page = st.session_state.get("admin_page", "概览")
    render_topbar(f"管理后台 / {admin_page}")
    if not st.session_state.get("admin_ok", False):
        intro, login = st.columns([1.15, 1], gap="large")
        with intro:
            render_page_head(
                "ADMIN · CAMPUS DESK", "校园事务管理",
                "管理端负责知识库、校园内容、通知与评测。学生端无需登录即可使用。",
            )
            st.markdown(CAMPUS_ILLUSTRATION, unsafe_allow_html=True)
        with login.container(border=True):
            st.markdown('<div class="cg-page-kicker">SIGN IN</div>', unsafe_allow_html=True)
            st.markdown("### 管理员登录")
            st.caption("请使用管理端口令进入工作台。")
            password = st.text_input("管理端口令", type="password")
            if st.button("进入管理后台", type="primary", width="stretch"):
                status, data = api_request("POST", "/api/admin/login", json={"password": password})
                if status == 200 and isinstance(data, dict):
                    st.session_state.admin_token = data.get("token")
                    st.session_state.admin_ok = True
                    st.rerun()
                elif status == 503:
                    st.error("后端未配置 ADMIN_PASSWORD，请在 .env 设置后重启服务。")
                elif status == 401:
                    st.error("管理员口令错误。")
                else:
                    st.error(f"登录失败：{status or '连接失败'} {data}")
        return

    if admin_page == "概览":
        render_admin_overview()
    elif admin_page == "知识库管理":
        render_admin_kb()
    elif admin_page == "通知管理":
        render_admin_notices()
    elif admin_page == "校园内容管理":
        render_campus_admin(campus_request)
    elif admin_page == "入库任务":
        render_admin_tasks()
    elif admin_page == "评测看板":
        render_admin_eval()
    elif admin_page == "日志管理":
        render_admin_logs()


def _render_brand(subtitle: str) -> None:
    """渲染侧栏品牌区。"""
    st.sidebar.markdown(
        f'<div class="cg-brand-row"><div class="cg-seal">百</div>'
        f'<div class="cg-brand">校园百事通<span>{html.escape(subtitle)}</span></div></div>',
        unsafe_allow_html=True,
    )


def _notice_meta_line(notice: dict[str, Any]) -> str:
    """通知的一行摘要：分类、部门、日期。"""
    parts = [notice.get("category", "其他")]
    if notice.get("dept"):
        parts.append(notice["dept"])
    parts.append(str(notice.get("publish_at", ""))[:10])
    return " · ".join(parts)


def _render_notice_body(notice: dict[str, Any]) -> None:
    """渲染通知详情：标签、正文、关联文档与链接、截止日期。"""
    tags = [notice.get("category", "其他")]
    if notice.get("pinned"):
        tags.append("置顶")
    if notice.get("source") == "自动":
        tags.append("系统自动生成")
    st.caption(" · ".join(tags) + f" ｜ {_notice_meta_line(notice)}")
    st.markdown(notice.get("content", ""))
    if notice.get("doc_title"):
        st.caption(f"关联文档：《{notice['doc_title']}》")
    if notice.get("link"):
        st.markdown(f"[查看原文]({notice['link']})")
    if notice.get("expires_at"):
        st.caption(f"有效期至 {notice['expires_at']}")


@st.dialog("通知详情")
def _show_notice_dialog(notice: dict[str, Any]) -> None:
    st.subheader(notice.get("title", ""))
    _render_notice_body(notice)


@st.dialog("全部通知", width="large")
def _show_all_notices_dialog() -> None:
    category = st.selectbox("分类", ["全部"] + NOTICE_CATEGORIES)
    params: dict[str, Any] = {"limit": 100}
    if category != "全部":
        params["category"] = category
    status, data = api_request("GET", "/api/notices", params=params)
    if status != 200 or not isinstance(data, dict):
        st.error("通知服务暂不可用")
        return
    items = data.get("notices", [])
    if not items:
        st.info("这个分类下暂时没有通知。")
        return
    for item in items:
        prefix = "置顶 · " if item.get("pinned") else ""
        with st.expander(f"{prefix}{item['title']}"):
            _render_notice_body(item)


def render_notice_center() -> None:
    """移动端可直达的通知阅读页；桌面侧栏仍保留通知对话框。"""
    render_topbar("通知阅读")
    render_page_head("NOTICE · CAMPUS BULLETIN", "最近通知", "校务安排与服务提醒，按分类查看。")
    category = st.segmented_control(
        "通知分类", ["全部", *NOTICE_CATEGORIES], default="全部",
        key="notice_center_category", label_visibility="collapsed",
    )
    params: dict[str, Any] = {"limit": 100}
    if category and category != "全部":
        params["category"] = category
    status, data = api_request("GET", "/api/notices", params=params)
    if status != 200 or not isinstance(data, dict):
        st.error("通知服务暂不可用，请稍后重试。")
        return
    items = data.get("notices", [])
    if not items:
        st.info("这个分类下暂时没有通知。")
        return
    for item in items:
        with st.container(border=True):
            st.caption(_notice_meta_line(item))
            st.markdown(f"### {item.get('title', '')}")
            _render_notice_body(item)


def _render_sidebar_notices() -> None:
    """侧栏通知：最新 3 条，点击看详情，底部进入全部通知。"""
    status, data = api_request("GET", "/api/notices", params={"limit": 3})
    if status != 200 or not isinstance(data, dict):
        st.sidebar.markdown('<div class="cg-notice empty">通知服务暂不可用</div>', unsafe_allow_html=True)
        return
    items = data.get("notices", [])
    if not items:
        st.sidebar.markdown('<div class="cg-notice empty">暂无通知</div>', unsafe_allow_html=True)
        return
    for item in items:
        title = item["title"]
        label = ("置顶 · " if item.get("pinned") else "") + (title if len(title) <= 20 else title[:19] + "…")
        if st.sidebar.button(label, key=f"notice_{item['notice_id']}", width="stretch"):
            _show_notice_dialog(item)
        st.sidebar.caption(_notice_meta_line(item))
    if st.sidebar.button("全部通知", key="notice_all", width="stretch"):
        _show_all_notices_dialog()


def render_main_sidebar() -> None:
    """渲染用户导航与最近通知。"""
    _render_brand("桂林电子科技大学 · 智能向导")
    if st.sidebar.button("＋ 新对话", width="stretch", type="primary"):
        _stop_chat_stream(keep_answer=False)
        st.session_state.messages = []
        st.session_state.pop("pending_query", None)
        st.session_state.page = "对话"
        st.rerun()

    st.sidebar.markdown('<div class="cg-nav-label">导航</div>', unsafe_allow_html=True)
    for page in PAGES:
        active = st.session_state.page == page and st.session_state.view == "main"
        if st.sidebar.button(
            page,
            key=f"nav_{page}",
            width="stretch",
            type="primary" if active else "secondary",
        ):
            if page == "管理后台":
                st.session_state.view = "admin"
                st.session_state.admin_page = "概览"
            else:
                st.session_state.view = "main"
                st.session_state.page = page
            st.rerun()

    st.sidebar.markdown('<div class="cg-nav-label">最近通知</div>', unsafe_allow_html=True)
    _render_sidebar_notices()


def render_admin_sidebar() -> None:
    """管理后台侧栏：返回主界面 + 后台模块导航。"""
    _render_brand("管理后台 · 校园事务")
    if st.sidebar.button("← 返回主界面", width="stretch"):
        st.session_state.view = "main"
        st.session_state.page = "对话"
        st.rerun()

    if st.session_state.get("admin_ok", False):
        st.sidebar.markdown('<div class="cg-nav-label">后台导航</div>', unsafe_allow_html=True)
        for module in ADMIN_PAGES:
            active = st.session_state.admin_page == module
            if st.sidebar.button(
                module,
                key=f"admin_nav_{module}",
                width="stretch",
                type="primary" if active else "secondary",
            ):
                st.session_state.admin_page = module
                st.rerun()
    else:
        st.sidebar.caption("请先完成管理员登录")

    if st.session_state.get("admin_ok"):
        if st.sidebar.button("退出登录", width="stretch"):
            api_request("POST", "/api/admin/logout", admin=True)
            st.session_state.admin_ok = False
            st.session_state.admin_token = None
            st.rerun()



def render_sidebar() -> None:
    """按当前视图渲染主界面或管理后台侧栏。"""
    if st.session_state.get("view") == "admin":
        render_admin_sidebar()
    else:
        render_main_sidebar()


def render_mobile_nav() -> None:
    """窄屏固定底栏；只在用户端显示，宽屏由 CSS 隐藏。"""
    if st.session_state.get("view") == "admin":
        return
    with st.container(key="mobile-nav"):
        columns = st.columns(5)
        pages = [("对话", "对话"), ("向导", "办事向导"), ("速查", "校园速查"), ("生活", "校园生活"), ("通知", "通知阅读")]
        for column, (label, page) in zip(columns, pages):
            active = st.session_state.page == page
            if column.button(label, key=f"mnav_{page}", width="stretch",
                             type="primary" if active else "secondary"):
                st.session_state.page = page
                st.rerun()


def main() -> None:
    """启动 Streamlit 应用。"""
    # auto：宽屏展开侧栏，窄屏自动收起，避免遮挡主内容。
    st.set_page_config(page_title="校园百事通", layout="wide", initial_sidebar_state="auto")
    st.markdown(CSS, unsafe_allow_html=True)
    st.session_state.setdefault("view", "main")
    st.session_state.setdefault("page", "对话")
    st.session_state.setdefault("admin_page", "概览")
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("admin_ok", False)
    st.session_state.setdefault("admin_token", None)

    render_sidebar()
    if st.session_state.view == "admin" or st.session_state.page != "对话":
        _stop_chat_stream(keep_answer=True)
    if st.session_state.view == "admin":
        render_admin()
        return

    page = st.session_state.page
    if page == "对话":
        render_chat()
    elif page == "办事向导":
        render_guide()
    elif page in CAMPUS_PAGES:
        render_topbar(page)
        render_campus(CAMPUS_PAGES[page], campus_request)
    elif page == "通知阅读":
        render_notice_center()
    else:
        render_chat()
    render_mobile_nav()


if __name__ == "__main__":
    main()
