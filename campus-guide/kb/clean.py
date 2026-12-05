# -*- coding: utf-8 -*-
"""知识层：文本清洗。

去除页眉页脚、页码行、水印与乱码，统一全角半角，合并被换行打断的句子。
"""
from __future__ import annotations

from kb.parse import ParsedPage


def clean_text(text: str) -> str:
    """清洗单页文本。

    Args:
        text: 原始文本。

    Returns:
        清洗后的文本，保留段落边界。

    Raises:
        TypeError: 输入不是字符串。
    """
    # TODO: 待实现
    raise NotImplementedError


def clean_pages(pages: list[ParsedPage]) -> list[ParsedPage]:
    """逐页清洗并保留页码。

    Args:
        pages: 解析后的按页文本列表。

    Returns:
        等长的按页文本列表，page 字段原样保留。

    Raises:
        TypeError: pages 结构不符合 ParsedPage。
    """
    # TODO: 待实现
    raise NotImplementedError
