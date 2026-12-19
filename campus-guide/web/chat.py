"""问答模式选择和资料检索结果。"""
from __future__ import annotations

import html
import re
from collections.abc import Callable
from typing import Any

import streamlit as st

import config
from answer_text import format_answer
from guide import start_guide
from source_cards import render_source_cards

MODES = {"ai": "AI 智能问答", "search": "资料检索"}


def render_mode_selector() -> str:
    st.session_state.setdefault("mode_choice", st.session_state.get("chat_mode", "ai"))
    mode = st.radio(
        "查询方式", list(MODES), format_func=MODES.get, horizontal=True,
        label_visibility="collapsed", key="mode_choice",
    )
    st.session_state.chat_mode = mode
    if mode == "search":
        st.caption("按输入原文检索校园资料，直接查看条款和章节。")
    else:
        st.caption("结合校园资料分项回答，支持连续追问。")
    return mode


def highlight(text: str, query: str) -> str:
    words = set(re.findall(r"[A-Za-z0-9]+", query))
    words.update(re.findall(r"(?=([一-鿿]{2}))", query))
    words.update(re.findall(r"(?<![一-鿿])[一-鿿](?![一-鿿])", query))
    if not words:
        return html.escape(text)
    pattern = "(" + "|".join(map(re.escape, sorted(words, key=len, reverse=True))) + ")"
    parts = re.split(pattern, text, flags=re.IGNORECASE)
    return "".join(
        f"<mark>{html.escape(part)}</mark>" if i % 2 else html.escape(part)
        for i, part in enumerate(parts)
    )


def render_search_results(message: dict[str, Any]) -> None:
    if message.get("error"):
        st.error(message["error"])
        return
    groups: dict[str, list[dict[str, Any]]] = {}
    for block in message["chunks"]:
        if block["score"] > 0:
            groups.setdefault(block.get("doc_id") or block["doc_title"], []).append(block)
    st.subheader(f"资料检索 · {len(groups)} 份相关文档")
    if not groups:
        st.info("未检索到匹配原文，请尝试简短的事项名称或关键词。")
    for blocks in groups.values():
        with st.container(border=True):
            st.text(blocks[0]["doc_title"])
            for block in blocks:
                page = f"第 {block['page']} 页" if block.get("page") else "原文"
                section = block.get("section_path") or "正文"
                label = "可能相关" if block["score"] < config.refuse_score() else "相关度"
                with st.expander(f"{section} · {page} · {label} {block['score']:.2f}", expanded=block is blocks[0]):
                    text = highlight(block["text"], message["query"])
                    st.markdown(f'<div style="white-space:pre-wrap">{text}</div>', unsafe_allow_html=True)
            url = blocks[0].get("source_url")
            if url and url.startswith(("https://", "http://")):
                st.link_button("打开原始资料", url)


STATUS_LABELS = {
    "answered": "有依据", "partial": "部分需核对", "clarify": "待补充",
    "refused": "未查到", "unavailable": "服务不可用", "interrupted": "回答中断",
}


def chat_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """取最近的智能问答轮次，按时间顺序返回 {role, content, status}。资料检索消息跳过。"""
    turns_left = config.context_turns()
    budget = config.context_chars()
    kept: list[dict[str, Any]] = []
    turns = 0
    for message in reversed(messages):
        content = message["content"]
        if message["role"] == "user":
            if message.get("mode", "ai") != "ai":
                continue
            item = {"role": "user", "content": str(content), "status": None}
            turns += 1
        else:
            if not isinstance(content, dict) or content.get("mode") == "search":
                continue
            item = {"role": "assistant", "content": content.get("answer") or "",
                    "status": content.get("result_status")}
        if len(item["content"]) > budget:
            break
        budget -= len(item["content"])
        kept.append(item)
        if turns >= turns_left:
            break
    kept.reverse()
    while kept and kept[0]["role"] == "assistant":
        kept.pop(0)
    return kept


def render_answer(result: dict[str, Any], msg_idx: int) -> str | None:
    """渲染一条回答。用户点击澄清选项或追问按钮时返回该文本。"""
    picked: str | None = None
    status = result.get("result_status")
    if status in STATUS_LABELS:
        st.caption(STATUS_LABELS[status])
    answer = result.get("answer") or ""
    clarification = result.get("clarification")
    question = (clarification or {}).get("question", "").strip()
    if question and question in answer:
        question = ""  # 澄清问题已在回答正文中，避免重复显示
    st.markdown(format_answer(answer))
    citations = result.get("citations") or []
    if citations:
        render_source_cards(citations, f"chat_{msg_idx}")
    if clarification:
        if question:
            st.markdown(question)
        for n, option in enumerate(clarification.get("options") or []):
            if st.button(option, key=f"clarify_{msg_idx}_{n}"):
                picked = option
    for n, text in enumerate(result.get("followups") or []):
        if st.button(text, key=f"followup_{msg_idx}_{n}"):
            picked = text
    return picked


def render_guide_button(result: dict[str, Any], msg_idx: int, api_request: Callable) -> None:
    guide = result.get("guide")
    if not guide:
        return
    matter_id, name = guide["matter_id"], guide.get("name") or "办事"
    key = f"guide_{msg_idx}_{matter_id}"
    previous = st.session_state.get("guide_state") or {}
    if previous.get("status") == "active" and previous["matter_id"] != matter_id:
        if not st.checkbox(f"结束当前的{previous['matter_name']}向导并切换事项", key=key + "_confirm"):
            return
    if st.button(f"进入{name}向导", key=key):
        start_guide(api_request, matter_id)
