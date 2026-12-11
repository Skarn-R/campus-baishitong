# -*- coding: utf-8 -*-
"""入口层：Streamlit 前端。

四个页面：对话、办事向导、评测看板、管理后台。
默认空态，调用真实后端；左侧「演示模式」开启后使用本地示例数据。
"""
from __future__ import annotations

import html
import json
import platform
import sys
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo_data import (  # noqa: E402
    DEMO_ABLATION,
    DEMO_DOCS,
    DEMO_EVAL,
    DEMO_KPIS,
    DEMO_MATTERS,
    DEMO_NOTICES,
    DEMO_TASKS,
    SUGGESTIONS,
    demo_answer,
    demo_stats,
)

import config  # noqa: E402

API_BASE_URL = config.api_base_url()
"""后端地址统一由 `config.py` 读取，不在前端重复解析环境变量。"""

SESSION_EXPIRED = "登录已过期，请重新登录。"
"""管理端令牌失效的统一提示文案。"""
PAGES = ("对话", "办事向导", "管理后台")
ADMIN_PAGES = ("概览", "知识库管理", "通知管理", "入库任务", "评测看板", "日志管理")
NOTICE_CATEGORIES = ["教务", "后勤", "财务", "学工", "其他"]

CSS = """
<style>
:root{
  --cg-ink:#1b2a3a; --cg-ink2:#5a6b7d; --cg-line:#e3e8ef; --cg-bg:#f4f6f9;
  --cg-pri:#1f4e79; --cg-side:#132c44;
}
.stApp{background:var(--cg-bg);}
.block-container{padding-top:1.2rem;padding-bottom:2rem;max-width:1120px;}
#MainMenu,footer{visibility:hidden;}
header[data-testid="stHeader"]{background:transparent;}
h1,h2,h3,h4{color:var(--cg-ink);}

/* sidebar */
section[data-testid="stSidebar"]{background:var(--cg-side);}
section[data-testid="stSidebar"] *{color:#c9d6e4;}
section[data-testid="stSidebar"] .cg-brand{font-size:20px;font-weight:700;color:#fff;letter-spacing:.5px;}
section[data-testid="stSidebar"] .cg-brand span{display:block;font-size:11px;font-weight:400;color:#8ba3bb;margin-top:4px;letter-spacing:.3px;}
section[data-testid="stSidebar"] .stButton>button{
  background:transparent !important;border:1px solid transparent !important;color:#c9d6e4 !important;
  text-align:left;justify-content:flex-start;border-radius:8px;font-size:13.5px;
}
section[data-testid="stSidebar"] .stButton>button p{color:inherit !important;}
section[data-testid="stSidebar"] .stButton>button:hover{background:#1a3a58 !important;color:#fff !important;}
section[data-testid="stSidebar"] .stButton>button[kind="primary"]{background:#1c3d5c !important;color:#fff !important;border-color:#2c5a80 !important;}
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"]{color:#8ba3bb;}
.cg-nav-label{font-size:11.5px;color:#7e95ac;letter-spacing:.4px;margin:18px 0 6px;}
.cg-user{display:flex;align-items:center;gap:10px;padding-top:12px;border-top:1px solid #23425f;font-size:12px;color:#9db2c7;}
.cg-user b{display:block;color:#e6eef6;font-size:12.5px;font-weight:600;}
.cg-user span{display:block;color:#8ba3bb;font-size:11.5px;margin-top:2px;}
.cg-avatar{width:30px;height:30px;border-radius:9px;background:#dfe8f3;color:#2c5f8f;display:grid;place-items:center;font-weight:700;}

/* main */
.cg-topbar{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid var(--cg-line);padding:0 0 14px;margin-bottom:20px;}
.cg-crumb{font-size:13px;color:var(--cg-ink2);}
.cg-crumb b{color:var(--cg-ink);font-weight:600;}
.cg-tags{display:flex;gap:8px;flex-wrap:wrap;}
.cg-tag{font-size:11.5px;padding:3px 9px;border-radius:20px;background:#e9f5ef;color:#2e7d5b;border:1px solid #cfe7dc;}
.cg-tag.gray{background:#f1f4f8;color:#5a6b7d;border-color:#e2e8f0;}
.cg-hero{background:linear-gradient(135deg,#1f4e79,#2c6a9e);color:#fff;border-radius:16px;padding:26px 28px;margin:4px 0 22px;}
.cg-hero h2{margin:0 0 6px;color:#fff;font-size:24px;}
.cg-hero p{margin:0;color:#d7e6f6;font-size:13.5px;line-height:1.7;}
.cg-section{font-size:13px;font-weight:700;color:var(--cg-ink);margin:16px 0 8px;border-left:3px solid var(--cg-pri);padding-left:8px;}
.cg-meta{display:flex;align-items:center;gap:8px;margin-bottom:10px;font-size:12px;color:var(--cg-ink2);}
.cg-badge{font-size:11px;padding:2px 8px;border-radius:6px;border:1px solid;}
.cg-badge.high{color:#2e7d5b;background:#e9f5ef;border-color:#cfe7dc;}
.cg-badge.medium{color:#8a6a1f;background:#fdf6e3;border-color:#ecdcb0;}
.cg-badge.low{color:#b5433a;background:#fdeeed;border-color:#f0c9c5;}
.cg-muted{color:#8fa2b5;font-size:12px;}
.cg-user-msg{max-width:72%;margin:0 0 18px auto;background:#eef4fb;border:1px solid #dce7f4;border-radius:12px;padding:12px 16px;color:var(--cg-ink);}
.cg-steps{display:flex;background:#fff;border:1px solid var(--cg-line);border-radius:12px;padding:14px 6px;box-shadow:0 8px 24px rgba(16,32,48,.06);margin:4px 0 18px;}
.cg-step{flex:1;text-align:center;font-size:12px;color:var(--cg-ink2);position:relative;}
.cg-step b{display:block;font-size:12.5px;color:var(--cg-ink);margin-top:2px;}
.cg-step:before{content:"";display:block;width:22px;height:22px;border-radius:50%;background:#eef2f7;color:#8fa2b5;margin:0 auto 6px;line-height:22px;font-weight:700;font-size:11px;}
.cg-step:nth-child(1):before{content:"1";} .cg-step:nth-child(2):before{content:"2";}
.cg-step:nth-child(3):before{content:"3";} .cg-step:nth-child(4):before{content:"4";}
.cg-step.done:before{background:#e9f5ef;color:#2e7d5b;}
.cg-step.now:before{background:var(--cg-pri);color:#fff;}
.cg-step.now b{color:var(--cg-pri);}
.cg-timeline{display:flex;margin-top:6px;}
.cg-timeline div{flex:1;font-size:12px;color:var(--cg-ink2);border-top:3px solid #e6ecf3;padding-top:8px;position:relative;}
.cg-timeline div:before{content:"";width:9px;height:9px;border-radius:50%;background:#cfd9e5;position:absolute;top:-6px;left:0;}
.cg-timeline div b{display:block;color:var(--cg-ink);font-size:12.5px;}
.cg-timeline div.on{border-color:var(--cg-pri);}
.cg-timeline div.on:before{background:var(--cg-pri);}
.cg-notice{padding:8px 10px;border-radius:8px;background:#1a3a58;margin-bottom:6px;}
.cg-notice b{display:block;color:#e6eef6 !important;font-size:12px;font-weight:600;line-height:1.5;}
.cg-notice span{display:block;color:#8ba3bb !important;font-size:11px;margin-top:2px;}
.cg-notice.empty{color:#8ba3bb;font-size:12px;background:transparent;border:1px dashed #2c5a80;}

/* streamlit containers */
div[data-testid="stChatMessage"]{background:#fff;border:1px solid var(--cg-line);border-radius:14px;padding:14px 16px;box-shadow:0 8px 24px rgba(16,32,48,.06);}
div[data-testid="stVerticalBlockBorderWrapper"]{background:#fff;border-color:var(--cg-line) !important;border-radius:14px;}
div[data-testid="stMetric"]{background:#fff;border:1px solid var(--cg-line);border-radius:12px;padding:14px 16px;}
div[data-testid="stChatInput"]{border-radius:14px;}
</style>
"""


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
    headers = dict(kwargs.pop("headers", {}) or {})
    token = st.session_state.get("admin_token")
    if admin and token:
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
        with httpx.Client(base_url=API_BASE_URL, timeout=timeout) as client:
            response = client.request(method, path, **kwargs)
            try:
                data: Any = response.json()
            except ValueError:
                data = response.text
            return response.status_code, data
    except httpx.HTTPError as exc:
        return 0, {"detail": f"无法连接后端 {API_BASE_URL}：{exc}"}


def offline_answer(reason: str) -> dict[str, Any]:
    """构造空态或接口未实现时的占位回答。"""
    return {
        "msg_id": None,
        "route": "qa",
        "matter": None,
        "confidence": {"level": "low", "reason": reason},
        "answer": reason + "。打开左侧“演示模式”可查看完整界面。",
        "steps": [],
        "checklist": [],
        "citations": [],
        "followups": [],
        "problems": [],
        "latency_ms": 0,
        "mode": "offline",
    }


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
        "mode": "api",
    }


def stream_ask(query: str, collector: dict[str, Any]) -> Iterator[str]:
    """调用流式 /api/ask；状态、出处和正文都通过同一个占位符输出。"""
    timeout = httpx.Timeout(90.0, connect=5.0)
    try:
        with httpx.Client(base_url=API_BASE_URL, timeout=timeout) as client:
            with client.stream("POST", "/api/ask", json={"query": query, "stream": True}) as response:
                if response.status_code != 200:
                    response.read()
                    try:
                        detail = response.json().get("detail", response.text)
                    except ValueError:
                        detail = response.text
                    collector["error"] = f"后端返回 {response.status_code}：{detail}"
                    yield collector["error"]
                    return
                event = ""
                for line in response.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                        continue
                    if not line.startswith("data:"):
                        continue
                    payload = json.loads(line[5:].strip())
                    if event == "citations":
                        collector["citations"] = payload
                        titles = "、".join(dict.fromkeys(f"《{c['doc_title']}》" for c in payload))
                        yield f"已找到 {len(payload)} 处出处：{titles}\n\n"
                    elif event == "delta":
                        yield payload.get("text", "")
                    elif event == "final":
                        collector["final"] = payload
                    elif event == "error":
                        collector["error"] = payload.get("detail", "生成失败")
                        yield f"\n\n{collector['error']}"
    except (httpx.HTTPError, ValueError) as exc:
        collector["error"] = f"无法连接后端 {API_BASE_URL}：{exc}"
        yield collector["error"]


def run_pending_question(query: str) -> None:
    """流式渲染一条待回答的问题，结束后把完整回答卡片存入会话。"""
    collector: dict[str, Any] = {}
    with st.chat_message("assistant"):
        # Plain text keeps Markdown/HTML from restructuring unfinished tokens in the DOM.
        output = st.empty()
        accumulated = ""
        for piece in stream_ask(query, collector):
            accumulated += piece
            output.text(accumulated)
        final = collector.get("final")
        if not final:
            message = offline_answer(collector.get("error", "后端没有返回回答"))
        else:
            message = _message_from_response(final)
        render_answer(message, len(st.session_state.messages), include_answer=False)
    st.session_state.messages.append({"role": "assistant", "content": message})


def submit_question(query: str) -> None:
    """记录用户问题；真实模式流式作答，演示模式显示示例回答。"""
    query = query.strip()
    if not query:
        return
    st.session_state.messages.append({"role": "user", "content": query})
    if st.session_state.get("demo_mode", False):
        st.session_state.messages.append({"role": "assistant", "content": demo_answer(query)})
    else:
        st.session_state.pending_query = query


def render_topbar(page: str) -> None:
    """渲染页面顶部的面包屑与状态标签。"""
    demo = st.session_state.get("demo_mode", False)
    chunks = demo_stats()["chunks"] if demo else None
    chunk_tag = f"知识库 {chunks} 块" if chunks else "知识库 —"
    mode_tag = "演示模式" if demo else "空态"
    mode_class = "" if demo else " gray"
    st.markdown(
        f"""<div class="cg-topbar">
        <div class="cg-crumb">校园百事通 / <b>{page}</b></div>
        <div class="cg-tags"><span class="cg-tag">{chunk_tag}</span><span class="cg-tag{mode_class}">{mode_tag}</span></div>
        </div>""",
        unsafe_allow_html=True,
    )


def render_answer(message: dict[str, Any], msg_idx: int, include_answer: bool = True) -> None:
    """渲染一张助手回答卡片：结论、步骤、清单、出处、追问与反馈。"""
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
        f"""<div class="cg-meta"><span class="cg-badge {level}">{level_label}</span>
        <span>{head}</span><span class="cg-muted">· {latency} ms</span></div>""",
        unsafe_allow_html=True,
    )

    if include_answer:
        st.markdown(message.get("answer", ""))

    steps = message.get("steps") or []
    if steps:
        st.markdown('<div class="cg-section">办理步骤</div>', unsafe_allow_html=True)
        for i, step in enumerate(steps, 1):
            st.markdown(f"{i}. {step}")

    checklist = message.get("checklist") or []
    if checklist:
        st.markdown('<div class="cg-section">材料清单（点击可勾选）</div>', unsafe_allow_html=True)
        for j, item in enumerate(checklist):
            name = item.get("item", "") if isinstance(item, dict) else str(item)
            where = item.get("where", "") if isinstance(item, dict) else ""
            done = bool(item.get("done", False)) if isinstance(item, dict) else False
            cols = st.columns([0.42, 0.58])
            with cols[0]:
                st.checkbox(name, value=done, key=f"chk_{msg_idx}_{j}")
            with cols[1]:
                if where:
                    st.caption(where)

    citations = message.get("citations") or []
    if citations:
        st.markdown('<div class="cg-section">出处</div>', unsafe_allow_html=True)
        cols = st.columns(min(3, len(citations)))
        for j, citation in enumerate(citations):
            idx = citation.get("idx", j + 1)
            page = citation.get("page")
            location = f"第 {page} 页" if page else "原文"
            title = citation.get("doc_title", "原文")
            with cols[j % len(cols)]:
                with st.popover(f"{idx} · {title[:14]} · {location}"):
                    section = citation.get("section") or citation.get("section_path") or ""
                    if section:
                        st.markdown(f"**{section}**")
                    st.markdown(f"> {citation.get('snippet', '')}")
                    source = citation.get("source") or citation.get("source_url") or ""
                    if source:
                        st.caption(source)

    problems = message.get("problems") or []
    if problems:
        reasons = [
            str(p.get("reason", p)) if isinstance(p, dict) else str(p)
            for p in problems[:3]
        ]
        st.warning("引用校验发现：" + "；".join(reasons))

    followups = message.get("followups") or []
    if followups:
        st.markdown('<div class="cg-section">你可以接着问</div>', unsafe_allow_html=True)
        cols = st.columns(min(3, len(followups)))
        for j, question in enumerate(followups):
            with cols[j % len(cols)]:
                if st.button(question, key=f"fu_{msg_idx}_{j}", width="stretch"):
                    submit_question(question)
                    st.rerun()

    msg_id = message.get("msg_id")
    if msg_id and message.get("mode") != "demo":
        st.caption("这条回答对你有帮助吗？")
        vote_cols = st.columns([1, 1, 5])
        feedback_key = f"feedback_{msg_id}"
        if vote_cols[0].button("👍 有帮助", key=f"up_{msg_id}"):
            status, result = api_request("POST", "/api/feedback", json={"msg_id": msg_id, "rating": "up"})
            st.session_state[feedback_key] = "已收到反馈" if status == 200 else f"提交失败：{result}"
        if vote_cols[1].button("👎 没帮助", key=f"down_{msg_id}"):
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


def render_chat() -> None:
    """渲染对话页。"""
    render_topbar("对话")
    if st.session_state.get("demo_mode") and not st.session_state.messages:
        st.session_state.messages = [
            {"role": "user", "content": "我是研一，下周去南宁出差三天，回来怎么报销？"},
            {"role": "assistant", "content": demo_answer("报销")},
        ]

    if not st.session_state.messages:
        st.markdown(
            """<div class="cg-hero"><h2>我是校园百事通</h2>
            <p>像问学长一样问校园事务：差旅报销、校园卡补办、缓考申请。
            每条回答都能点回原文，没有依据时会直接说不知道。</p></div>""",
            unsafe_allow_html=True,
        )
        st.markdown('<div class="cg-section">试试这样问</div>', unsafe_allow_html=True)
        cols = st.columns(3)
        for i, (title, desc, question) in enumerate(SUGGESTIONS):
            with cols[i % 3]:
                with st.container(border=True):
                    st.markdown(f"**{title}**")
                    st.caption(desc)
                    if st.button("问一问", key=f"sug_{i}", width="stretch"):
                        submit_question(question)
                        st.rerun()

    for idx, message in enumerate(st.session_state.messages):
        if message["role"] == "user":
            st.markdown(
                f'<div class="cg-user-msg">{html.escape(message["content"])}</div>',
                unsafe_allow_html=True,
            )
        else:
            with st.chat_message("assistant"):
                render_answer(message["content"], idx)

    pending = st.session_state.pop("pending_query", None)
    if pending:
        run_pending_question(pending)

    prompt = st.chat_input("问点什么…… 例如：校园卡丢了去哪补？")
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
    """渲染真实办事向导：逐项追问、回退、取消和完成清单。"""
    render_topbar("办事向导")
    st.markdown(
        """<div class="cg-hero"><h2>办事向导</h2>
        <p>选择事项后，我会逐项询问必要信息，再整理材料清单和办理步骤。</p></div>""",
        unsafe_allow_html=True,
    )
    status, data = api_request("GET", "/api/matters")
    if status != 200 or not isinstance(data, dict):
        st.error(f"暂时无法读取事项列表：{status} {data}")
        return
    matters = data.get("matters", [])
    if not matters:
        st.info("当前还没有配置可用事项。")
        return

    state = st.session_state.get("guide_state")
    if not state:
        matter_names = {item["name"]: item for item in matters}
        selected = st.selectbox("选择办理事项", list(matter_names))
        st.caption(matter_names[selected]["draft_notice"])
        if st.button("开始向导", type="primary"):
            result, response = api_request(
                "POST", "/api/sop/start", json={"matter_id": matter_names[selected]["id"]}
            )
            if result == 200 and isinstance(response, dict):
                st.session_state.guide_state = response
                st.rerun()
            else:
                st.error(f"无法开始向导：{result} {response}")
        return

    if state.get("status") == "active":
        st.info(state["draft_notice"])
        st.markdown(f"**{state['matter_name']}**")
        st.write(state.get("ask") or "请继续提供信息。")
        answer = st.text_input("你的回答", key=f"sop_answer_{state['session_id']}_{state.get('current_slot')}")
        c1, c2, c3 = st.columns([2, 1, 1])
        if c1.button("提交回答", type="primary", disabled=not answer.strip()):
            _submit_sop_step(answer)
            st.rerun()
        if c2.button("上一步", disabled=not state.get("slots")):
            _submit_sop_step("上一步")
            st.rerun()
        if c3.button("取消向导"):
            api_request("POST", f"/api/sop/{state['session_id']}/cancel")
            st.session_state.guide_state = None
            st.rerun()
        error = st.session_state.pop("guide_error", None)
        if error:
            st.error(error)
        if state.get("slots"):
            with st.expander("已提供的信息"):
                for key, value in state["slots"].items():
                    st.write(f"- **{key}**：{value}")
        return

    st.success(f"{state['matter_name']}：信息已收集完成。")
    st.warning(state["draft_notice"])
    st.markdown("#### 办理步骤")
    for index, step in enumerate(state.get("steps", []), 1):
        st.markdown(f"{index}. {step}")
    st.markdown("#### 材料清单")
    for index, item in enumerate(state.get("checklist", [])):
        c1, c2 = st.columns([0.45, 0.55])
        c1.checkbox(item["item"], key=f"guide_{state['session_id']}_{index}")
        c2.caption(item["where"])
    st.caption(f"办理地点：{state.get('office') or '资料未提供'}｜时限：{state.get('deadline') or '资料未提供'}")
    export = [state["matter_name"], state["draft_notice"], "", "办理步骤："]
    export.extend(f"{i}. {step}" for i, step in enumerate(state.get("steps", []), 1))
    export += ["", "材料清单："]
    export.extend(f"- [ ] {item['item']}：{item['where']}" for item in state.get("checklist", []))
    st.download_button("导出清单", "\n".join(export), file_name=f"{state['matter_id']}-清单.txt", mime="text/plain")
    if st.button("开始另一个事项"):
        st.session_state.guide_state = None
        st.rerun()


def render_admin_overview() -> None:
    """管理后台 · 概览：知识库规模、模型状态与后端健康。"""
    if st.session_state.get("demo_mode"):
        stats = demo_stats()
        cols = st.columns(4)
        cols[0].metric("文档数", stats["docs"])
        cols[1].metric("知识块", stats["chunks"])
        cols[2].metric("平均响应", f"{stats['avg_latency_ms']} ms")
        cols[3].metric("模型", "DeepSeek" if stats["llm"] else "抽取模式")
        st.markdown('<div class="cg-section">系统状态（演示数据）</div>', unsafe_allow_html=True)
        st.caption("演示模式不请求真实后端；关闭演示模式后显示健康检查与运行统计。")
        return

    health_status, health = api_request("GET", "/api/health")
    stats_status, stats = api_request("GET", "/api/stats")
    cols = st.columns(4)
    if stats_status == 200 and isinstance(stats, dict):
        latency = stats.get("avg_latency_ms")
        cols[0].metric("文档数", stats.get("docs", "—"))
        cols[1].metric("知识块", stats.get("chunks", "—"))
        cols[2].metric("平均响应", f"{latency} ms" if latency else "—")
        cols[3].metric("模型", "DeepSeek" if stats.get("llm") else "抽取模式")
    else:
        for col, label in zip(cols, ("文档数", "知识块", "平均响应", "模型")):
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
        f"API_BASE_URL={API_BASE_URL}\nPython={platform.python_version()}\n演示模式=关闭",
        language="text",
    )


def render_admin_kb() -> None:
    """管理后台 · 知识库管理：上传、元数据、重建、文档与切块。"""
    demo = st.session_state.get("demo_mode", False)
    if demo:
        st.caption("演示模式：不会写入真实知识库；以下为示例文档。")
        st.dataframe(DEMO_DOCS, width="stretch", hide_index=True)
        return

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
    if st.session_state.get("demo_mode"):
        st.markdown('<div class="cg-section">入库任务（演示数据）</div>', unsafe_allow_html=True)
        st.dataframe(DEMO_TASKS, width="stretch", hide_index=True)
        st.caption("演示数据仅用于界面验收；真实任务列表来自 /api/admin/tasks。")
        return

    st.markdown('<div class="cg-section">入库任务</div>', unsafe_allow_html=True)
    if st.button("刷新任务"):
        st.rerun()
    status, data = api_request("GET", "/api/admin/tasks", admin=True)
    if status == 200 and isinstance(data, dict):
        tasks = data.get("tasks", [])
        if tasks:
            st.dataframe(tasks, width="stretch", hide_index=True)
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
    if st.session_state.get("demo_mode"):
        st.markdown('<div class="cg-section">通知（演示数据）</div>', unsafe_allow_html=True)
        st.dataframe(DEMO_NOTICES, width="stretch", hide_index=True)
        st.caption("演示数据仅用于界面验收；关闭演示模式后可发布真实通知。")
        return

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
    """管理后台 · 评测看板：四个指标、三组对照与消融实验。"""
    if st.session_state.get("demo_mode"):
        cols = st.columns(4)
        for col, kpi in zip(cols, DEMO_KPIS):
            col.metric(kpi["label"], kpi["value"], kpi["delta"])
        st.markdown('<div class="cg-section">三组对照（演示数据）</div>', unsafe_allow_html=True)
        st.dataframe(DEMO_EVAL, width="stretch", hide_index=True)
        st.markdown('<div class="cg-section">消融实验（演示数据）</div>', unsafe_allow_html=True)
        st.dataframe(DEMO_ABLATION, width="stretch", hide_index=True)
        st.caption("演示数据仅用于界面验收；真实指标需运行 eval/run_eval.py。")
        return
    st.markdown('<div class="cg-section">评测看板</div>', unsafe_allow_html=True)
    status, data = api_request("GET", "/api/eval/summary")
    if status != 200 or not isinstance(data, dict):
        st.error(f"无法读取评测汇总：{status} {data}")
        return
    if not data.get("available"):
        st.info("还没有评测结果。运行下面命令后会在这里显示指标：")
        st.code(
            ".venv\\Scripts\\python.exe -m eval.run_eval --api-base http://127.0.0.1:8000",
            language="bat",
        )
        st.caption("评测集基于 3 篇示例文档，属于基线评测；正式资料到位后需重新出题。")
        return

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
                "出处命中率": f"{item['cite_hit_rate']:.1%}",
                "答案正确率": f"{item['answer_correct_rate']:.1%}" if item.get("answer_questions") else "—",
                "拒答正确率": f"{item['refuse_correct_rate']:.1%}" if item.get("refuse_questions") else "—",
                "引用校验通过率": f"{item['citation_pass_rate']:.1%}" if item.get("citation_pass_rate") is not None else "—",
                "平均延迟": f"{item['avg_latency_ms']} ms",
                "p95延迟": f"{item.get('p95_latency_ms', 0)} ms",
                "请求错误": item.get("request_errors", 0),
                "降级回答": item.get("degraded_answers", 0),
            }
            for item in group
        ]
        st.dataframe(rows, width="stretch", hide_index=True)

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
    st.caption("答案达标需覆盖题库人工标注的全部原子要点；无引用要求组不计算引用校验通过率。请求错误与成功响应中的抽取式降级分开统计。逐题明细见 eval/results/per_question.csv。")


def _format_size(size: int) -> str:
    """把字节数格式化为易读大小。"""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def render_admin_logs() -> None:
    """管理后台 · 日志管理：查看、筛选、搜索与删除按日日志。"""
    if st.session_state.get("demo_mode"):
        st.info("演示模式不展示真实日志；关闭演示模式并用管理员账号登录后可查看。")
        return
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
    demo = st.session_state.get("demo_mode", False)
    if not demo and not st.session_state.get("admin_ok", False):
        st.markdown('<div class="cg-section">管理员登录</div>', unsafe_allow_html=True)
        st.caption("学生端无需登录；管理端负责上传、入库与评测。")
        password = st.text_input("管理端口令", type="password")
        if st.button("进入管理后台"):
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
    elif admin_page == "入库任务":
        render_admin_tasks()
    elif admin_page == "评测看板":
        render_admin_eval()
    elif admin_page == "日志管理":
        render_admin_logs()


def _on_demo_change() -> None:
    """切换演示模式时清空会话，避免演示数据混入空态。"""
    st.session_state.messages = []
    if not st.session_state.demo_mode:
        st.session_state.admin_ok = False
        st.session_state.admin_token = None


def _render_brand(subtitle: str) -> None:
    """渲染侧栏品牌区。"""
    st.sidebar.markdown(
        f'<div class="cg-brand">校园百事通<span>{subtitle}</span></div>',
        unsafe_allow_html=True,
    )


def _render_demo_toggle() -> None:
    """渲染演示模式开关与说明。"""
    st.sidebar.toggle(
        "演示模式",
        key="demo_mode",
        on_change=_on_demo_change,
        help="演示模式使用本地示例数据，仅用于界面验收；关闭后页面调用真实后端接口。",
    )
    if st.session_state.demo_mode:
        st.sidebar.caption("演示数据，不代表真实后端")
    else:
        st.sidebar.caption("空态：调用真实接口，未实现时显示 501")


def _render_user_card() -> None:
    """渲染侧栏底部用户信息。"""
    st.sidebar.markdown('<div style="height:18vh"></div>', unsafe_allow_html=True)
    st.sidebar.markdown(
        """<div class="cg-user"><div class="cg-avatar">周</div>
        <div><b>周同学 · 研一</b><span>计算机技术 · 2026 级</span></div></div>""",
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


def _render_sidebar_notices() -> None:
    """真实模式下的侧栏通知：最新 3 条，点击看详情，底部进入全部通知。"""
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
    """主界面侧栏：对话 / 办事向导 / 管理后台。"""
    _render_brand("桂电南宁研究院 · 智能向导")
    if st.sidebar.button("＋ 新对话", width="stretch", type="primary"):
        st.session_state.messages = []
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
    if st.session_state.demo_mode:
        for notice in DEMO_NOTICES:
            st.sidebar.markdown(
                f'<div class="cg-notice"><b>{notice["title"]}</b>'
                f'<span>{notice["date"]} · {notice["dept"]}</span></div>',
                unsafe_allow_html=True,
            )
    else:
        _render_sidebar_notices()

    _render_demo_toggle()
    _render_user_card()


def render_admin_sidebar() -> None:
    """管理后台侧栏：返回主界面 + 后台模块导航。"""
    _render_brand("管理后台 · 知识库与评测")
    if st.sidebar.button("← 返回主界面", width="stretch"):
        st.session_state.view = "main"
        st.session_state.page = "对话"
        st.rerun()

    demo = st.session_state.get("demo_mode", False)
    if demo or st.session_state.get("admin_ok", False):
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
        st.sidebar.caption("请先在主界面完成管理员登录")

    if st.session_state.get("admin_ok") and not demo:
        if st.sidebar.button("退出登录", width="stretch"):
            api_request("POST", "/api/admin/logout", admin=True)
            st.session_state.admin_ok = False
            st.session_state.admin_token = None
            st.rerun()

    _render_demo_toggle()
    _render_user_card()


def render_sidebar() -> None:
    """按当前视图渲染主界面或管理后台侧栏。"""
    if st.session_state.get("view") == "admin":
        render_admin_sidebar()
    else:
        render_main_sidebar()


def main() -> None:
    """启动 Streamlit 应用。"""
    st.set_page_config(page_title="校园百事通", layout="wide", initial_sidebar_state="expanded")
    st.markdown(CSS, unsafe_allow_html=True)
    st.session_state.setdefault("view", "main")
    st.session_state.setdefault("page", "对话")
    st.session_state.setdefault("admin_page", "概览")
    st.session_state.setdefault("messages", [])
    st.session_state.setdefault("demo_mode", False)
    st.session_state.setdefault("admin_ok", False)
    st.session_state.setdefault("admin_token", None)

    render_sidebar()
    if st.session_state.view == "admin":
        render_admin()
        return

    page = st.session_state.page
    if page == "对话":
        render_chat()
    elif page == "办事向导":
        render_guide()
    else:
        render_chat()


if __name__ == "__main__":
    main()
