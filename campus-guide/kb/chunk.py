# -*- coding: utf-8 -*-
"""知识层：按标题层级切块并生成元数据。

块是检索、引用与评测的最小单位；chunk_id 必须稳定、可回溯。
"""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from kb.parse import ParsedPage


class DocMeta(TypedDict):
    """文档级元数据，由建库流程从文件与登记表得到。"""

    doc_id: str
    doc_title: str
    dept: str | None
    effective_date: str | None
    audience: list[str]
    source_url: str | None


class Section(TypedDict):
    """按标题层级切出的章节片段。"""

    section_path: str
    """标题路径，例如“第三章 报销标准 > 第二节 城市间交通费”。"""
    page: int | None
    text: str


class ChunkMetadata(TypedDict):
    """知识块唯一格式，与需求文档 4.4 的 JSON 字段一致。"""

    chunk_id: str
    doc_id: str
    doc_title: str
    section_path: str
    page: int | None
    text: str
    dept: str | None
    effective_date: str | None
    status: str
    superseded_by: str | None
    audience: list[str]
    source_url: str | None
    updated_at: str


def build_doc_id(path: Path, content: bytes) -> str:
    """生成稳定的文档 ID。

    Args:
        path: 原始文件路径。
        content: 文件字节内容。

    Returns:
        文档唯一标识。

    Raises:
        ValueError: 路径或内容为空。
    """
    # TODO: 待实现
    raise NotImplementedError


def build_chunk_id(doc_id: str, page: int | None, index: int) -> str:
    """生成稳定的块 ID，保证重跑幂等。

    Args:
        doc_id: 所属文档 ID。
        page: 页码；无页码时为 None。
        index: 文档内块序号。

    Returns:
        块唯一标识。

    Raises:
        ValueError: doc_id 为空或 index 为负。
    """
    # TODO: 待实现
    raise NotImplementedError


def split_sections(pages: list[ParsedPage]) -> list[Section]:
    """按“第X章 / 第X节 / 一、/（一）”等标题层级切出章节。

    Args:
        pages: 已清洗的按页文本列表。

    Returns:
        带 section_path 与页码的章节列表。

    Raises:
        ValueError: 页码信息缺失或标题层级无法解析。
    """
    # TODO: 待实现
    raise NotImplementedError


def chunk_document(
    pages: list[ParsedPage],
    meta: DocMeta,
    chunk_size: int,
    overlap: int,
) -> list[ChunkMetadata]:
    """把一个文档切成带完整元数据的知识块。

    Args:
        pages: 已清洗的按页文本列表。
        meta: 文档级元数据。
        chunk_size: 单块目标字数。
        overlap: 相邻块重叠字数。

    Returns:
        知识块列表，每块满足 ChunkMetadata 契约。

    Raises:
        ValueError: chunk_size 或 overlap 非法。
        RuntimeError: 切块结果为空。
    """
    # TODO: 待实现
    raise NotImplementedError
