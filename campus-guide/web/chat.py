"""问答模式选择和资料检索结果。"""
from __future__ import annotations

import html
import re
from collections.abc import Callable
from typing import Any

import streamlit as st

import config
from guide import start_guide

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


def chat_context(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    turns = []
    budget = config.context_chars()
    active_id = None
    pending = None
    count = 0
    for message in reversed(messages):
        if message["role"] != "assistant":
            continue
        result = message["content"]
        parts = result.get("sections", [])
        if not parts or result.get("result_status") in ("unavailable", "interrupted"):
            continue
        topic = "、".join(part["topic"] for part in parts)[:320]
        size = len(topic) + len(result["query"])
        if size > budget:
            break
        if not turns and len(parts) == 1:
            active_id = parts[0].get("matter_id")
            pending = parts[0].get("pending_field")
            count = parts[0].get("clarification_count", 0)
        turns.append({"topic": topic, "query": result["query"]})
        budget -= size
        if len(turns) >= config.context_turns():
            break
    if not turns:
        return None
    return {"active_topic": turns[0]["topic"], "active_matter_id": active_id, "recent_turns": turns[::-1],
            "pending_field": pending, "clarification_count": count}


def render_listing(section: dict[str, Any]) -> None:
    st.text(section.get("summary", ""))
    rows = []
    for item in section["items"]:
        row = {"项目": item["name"]}
        for key, label in (("hours", "时间"), ("location", "地点")):
            if item.get(key) is not None:
                row[label] = item[key] or "未列明"
        row["出处"] = f"[{item['citation']}]"
        rows.append(row)
    for start in range(0, len(rows), 10):
        batch = rows[start:start + 10]
        if not start:
            st.table(batch)
        else:
            with st.expander(f"第 {start + 1} 至 {start + len(batch)} 项"):
                st.table(batch)


def render_sections(sections: list[dict[str, Any]], msg_idx: int, api_request: Callable) -> None:
    labels = {"answered": "有依据", "partial": "部分有依据", "refused": "资料不足",
              "clarify": "待补充", "interrupted": "回答中断", "conflict": "材料有差异"}
    for section in sections:
        with st.container(border=True):
            topic = section["topic"]
            title = html.escape(topic)
            label = labels[section["status"]]
            st.markdown(f'<div class="cg-section">{title} · {label}</div>', unsafe_allow_html=True)
            if section.get("items"):
                render_listing(section)
            else:
                st.text(section["answer"])
            if not section["guide_available"]:
                continue
            matter_id = section["matter_id"]
            key = f"guide_{msg_idx}_{section['task_id']}"
            previous = st.session_state.get("guide_state") or {}
            if previous.get("status") == "active" and previous["matter_id"] != matter_id:
                if not st.checkbox(f"结束当前的{previous['matter_name']}向导并切换事项", key=key + "_confirm"):
                    continue
            if st.button(f"进入{topic}向导", key=key):
                start_guide(api_request, matter_id)
