# -*- coding: utf-8 -*-
"""入口层：Streamlit 四页骨架。

只负责页面结构与占位；所有业务能力通过后端 HTTP 接口提供。
"""
from __future__ import annotations

import os

import streamlit as st

API_BASE_URL = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")

PAGES = ("对话", "办事向导", "评测看板", "管理后台")


def render_chat() -> None:
    """渲染对话页骨架。

    Returns:
        无。

    Raises:
        无。
    """
    st.header("对话")
    st.caption("提问、回答卡片、材料勾选、出处抽屉")
    # TODO: 待实现
    st.info("TODO: 待实现")


def render_procedure() -> None:
    """渲染办事向导页骨架。

    Returns:
        无。

    Raises:
        无。
    """
    st.header("办事向导")
    st.caption("四步进度、材料清单、时间线、导出")
    # TODO: 待实现
    st.info("TODO: 待实现")


def render_eval() -> None:
    """渲染评测看板页骨架。

    Returns:
        无。

    Raises:
        无。
    """
    st.header("评测看板")
    st.caption("四个指标、三组对照、消融表")
    # TODO: 待实现
    st.info("TODO: 待实现")


def render_admin() -> None:
    """渲染管理后台页骨架。

    Returns:
        无。

    Raises:
        无。
    """
    st.header("管理后台")
    st.caption("上传文档、查看入库任务与文档状态")
    # TODO: 待实现
    st.info("TODO: 待实现")


def main() -> None:
    """启动 Streamlit 应用。

    Returns:
        无。

    Raises:
        无。
    """
    st.set_page_config(page_title="校园百事通", layout="wide")
    st.sidebar.title("校园百事通")
    st.sidebar.caption("桂电南宁研究院 · 智能向导")
    page = st.sidebar.radio("导航", PAGES)
    st.sidebar.caption(f"API: {API_BASE_URL}")

    renderers = {
        "对话": render_chat,
        "办事向导": render_procedure,
        "评测看板": render_eval,
        "管理后台": render_admin,
    }
    renderers[page]()


if __name__ == "__main__":
    main()
