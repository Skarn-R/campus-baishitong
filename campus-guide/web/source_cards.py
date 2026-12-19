# -*- coding: utf-8 -*-
"""参考来源：收起的 expander 内以两列卡片网格展示，每张卡片只含编号、文档标题和章节路径。"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import streamlit as st

from answer_text import to_superscript

# check_citation(chunk_id) -> (status, data)，与 api_request 返回值一致
CheckCitation = Callable[[str], tuple[int, Any]]


def render_source_cards(citations: list[dict[str, Any]], key: str,
                        check_citation: CheckCitation | None = None) -> None:
    items = sorted(citations, key=lambda item: item.get("idx") or 0)
    with st.expander(f"参考来源（{len(citations)}）", expanded=False):
        for start in range(0, len(items), 2):
            columns = st.columns(2)
            for column, item in zip(columns, items[start:start + 2]):
                with column:
                    _render_card(item, key, check_citation)


def _render_card(item: dict[str, Any], key: str, check_citation: CheckCitation | None) -> None:
    idx = item.get("idx")
    title = item.get("doc_title") or "未命名资料"
    with st.container(border=True):
        number = to_superscript(idx) if idx is not None else ""
        st.markdown(f"**{number}** 《{title}》")
        if item.get("section_path"):
            st.caption(item["section_path"])
        chunk_id = item.get("chunk_id")
        if check_citation and chunk_id and st.button("核对出处", key=f"cite_{key}_{idx}"):
            status, source = check_citation(chunk_id)
            if status == 200:
                st.caption(source["source_status"])
                if source.get("snippet"):
                    st.text(source["snippet"])
            elif status == 404:
                st.info("此出处目前不可查看。")
            else:
                st.warning("暂时无法查询出处状态。")
