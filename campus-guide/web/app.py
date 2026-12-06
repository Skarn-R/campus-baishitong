# -*- coding: utf-8 -*-
"""入口层：Streamlit 前端。

四个页面：对话、办事向导、评测看板、管理后台。
默认空态，调用真实后端；左侧「演示模式」开启后使用本地示例数据。
"""
from __future__ import annotations

import html
import os
import platform
import sys
from pathlib import Path
from typing import Any

import httpx
import streamlit as st
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent))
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

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

API_BASE_URL = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
PAGES = ("对话", "办事向导", "管理后台")
ADMIN_PAGES = ("概览", "知识库管理", "入库任务", "评测看板")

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
    try:
        with httpx.Client(base_url=API_BASE_URL, timeout=3.0) as client:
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


def ask_backend(query: str) -> dict[str, Any]:
    """调用真实 /api/ask；501 或连接失败时返回占位回答。"""
    status, data = api_request("POST", "/api/ask", json={"query": query})
    if status == 200 and isinstance(data, dict):
        return {
            "route": data.get("route", "qa"),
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
    detail = data.get("detail") if isinstance(data, dict) else str(data)
    if status == 501:
        return offline_answer("后端问答接口尚未实现（501）")
    return offline_answer(f"后端返回 {status or '连接失败'}：{detail}")


def submit_question(query: str) -> None:
    """把用户问题与回答追加到会话状态。"""
    query = query.strip()
    if not query:
        return
    st.session_state.messages.append({"role": "user", "content": query})
    if st.session_state.get("demo_mode", False):
        answer = demo_answer(query)
    else:
        answer = ask_backend(query)
    st.session_state.messages.append({"role": "assistant", "content": answer})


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


def render_answer(message: dict[str, Any], msg_idx: int) -> None:
    """渲染一张助手回答卡片：结论、步骤、清单、出处、追问。"""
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

    prompt = st.chat_input("问点什么…… 例如：校园卡丢了去哪补？")
    if prompt:
        submit_question(prompt)
        st.rerun()


def render_guide() -> None:
    """渲染办事向导页：四步进度、材料清单、时间线与导出。"""
    render_topbar("办事向导")
    if not st.session_state.get("demo_mode"):
        st.markdown(
            """<div class="cg-hero"><h2>办事向导</h2>
            <p>把“告诉你怎么做”变成“陪你办完”。事项配置尚未接入后端，
            打开左侧演示模式可查看完整向导。</p></div>""",
            unsafe_allow_html=True,
        )
        st.info("实现阶段从 agent/sop/matters/*.yaml 读取事项；当前骨架为空。")
        return

    names = [matter["name"] for matter in DEMO_MATTERS]
    choice = st.selectbox("选择事项", names, index=0)
    matter = next(item for item in DEMO_MATTERS if item["name"] == choice)

    steps_html = "".join(
        f'<div class="cg-step {step.get("state", "")}"><b>{step["label"]}</b>{step["value"]}</div>'
        for step in matter.get("progress", [])
    )
    st.markdown(f'<div class="cg-steps">{steps_html}</div>', unsafe_allow_html=True)

    left, right = st.columns([1.15, 1])
    with left:
        with st.container(border=True):
            st.markdown(f"#### {matter['name']} · 材料清单")
            st.caption(f"{len(matter['materials'])} 项材料 · {matter['office']}")
            for k, item in enumerate(matter["materials"]):
                st.checkbox(
                    item["item"],
                    key=f"guide_{matter['id']}_{k}",
                    help=item.get("where", ""),
                )
            st.caption(f"截止：{matter['deadline']} · 电话：{matter['phone']}")
    with right:
        with st.container(border=True):
            st.markdown("#### 办理步骤")
            for j, step in enumerate(matter["steps"], 1):
                st.markdown(f"{j}. {step}")

    with st.container(border=True):
        st.markdown("#### 时间线")
        timeline_html = "".join(
            f'<div class="{item.get("state", "")}"><b>{item["date"]}</b>{item["label"]}</div>'
            for item in matter.get("timeline", [])
        )
        st.markdown(f'<div class="cg-timeline">{timeline_html}</div>', unsafe_allow_html=True)

    export_lines = [f"{matter['name']} · 材料清单", ""]
    for i, item in enumerate(matter["materials"], 1):
        export_lines.append(f"{i}. {item['item']}（{item.get('where', '')}）")
    export_lines += [
        "",
        f"截止：{matter['deadline']}",
        f"窗口：{matter['office']}",
        f"电话：{matter['phone']}",
    ]

    c1, c2 = st.columns(2)
    with c1:
        st.download_button(
            "导出清单",
            data="\n".join(export_lines).encode("utf-8"),
            file_name=f"{matter['name']}-材料清单.txt",
            mime="text/plain",
            width="stretch",
        )
    with c2:
        if st.button("问一问", key=f"ask_guide_{matter['id']}", width="stretch"):
            submit_question(f"{matter['name']}怎么办？")
            st.session_state.page = "对话"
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
            st.error("登录已过期，请重新登录。")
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
            st.error("登录已过期，请重新登录。")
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
            st.error("登录已过期，请重新登录。")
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
            st.error("登录已过期，请重新登录。")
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
        st.warning("登录已过期，请重新登录。")
    else:
        st.error(f"无法获取任务：{status} {data}")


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
    st.info("评测指标需运行 eval/run_eval.py 后由 /api/stats 提供；当前为骨架。")
    st.code(
        f"API_BASE_URL={API_BASE_URL}\nPython={platform.python_version()}\n演示模式=关闭",
        language="text",
    )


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
    elif admin_page == "入库任务":
        render_admin_tasks()
    elif admin_page == "评测看板":
        render_admin_eval()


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
        st.sidebar.markdown(
            '<div class="cg-notice empty">通知接口尚未接入</div>',
            unsafe_allow_html=True,
        )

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
