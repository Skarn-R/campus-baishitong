# -*- coding: utf-8 -*-
"""知识层：文档解析。

输入原始文件，输出按页组织的纯文本。页码是引用卡片可追溯的前提。
"""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict


class ParsedPage(TypedDict):
    """单页解析结果。"""

    page: int | None
    """页码；无页码概念的文件（txt/md）为 None。"""
    text: str
    """该页纯文本，保留原始换行。"""


SUPPORTED_SUFFIXES: tuple[str, ...] = (".pdf", ".docx", ".txt", ".md")
"""当前支持的扩展名，与需求文档 4.1 的数据形式一致。"""


def parse_document(path: Path) -> list[ParsedPage]:
    """解析单个文档为按页组织的文本。

    Args:
        path: 原始文件路径。

    Returns:
        按页组织的文本列表，每项包含 page 与 text。

    Raises:
        FileNotFoundError: 文件不存在。
        ValueError: 扩展名不在 SUPPORTED_SUFFIXES 中。
        RuntimeError: 文件无法解析或没有文字层。
    """
    # TODO: 待实现
    raise NotImplementedError


def parse_pdf(path: Path) -> list[ParsedPage]:
    """解析 PDF，逐页抽取文字层并保留页码。

    Args:
        path: PDF 文件路径。

    Returns:
        按页组织的文本列表。

    Raises:
        RuntimeError: PDF 没有文字层或解析失败。
    """
    # TODO: 待实现
    raise NotImplementedError


def parse_docx(path: Path) -> list[ParsedPage]:
    """解析 Word 文档，段落与表格分开输出。

    Args:
        path: .docx 文件路径。

    Returns:
        文本列表；docx 无固定页码，page 为 None。

    Raises:
        RuntimeError: 文档损坏或无法读取。
    """
    # TODO: 待实现
    raise NotImplementedError


def parse_text(path: Path) -> list[ParsedPage]:
    """解析纯文本或 Markdown。

    Args:
        path: .txt 或 .md 文件路径。

    Returns:
        单元素列表，page 为 None。

    Raises:
        RuntimeError: 文件编码无法识别。
    """
    # TODO: 待实现
    raise NotImplementedError
