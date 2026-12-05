# -*- coding: utf-8 -*-
"""答案生成。

组装系统提示词与材料，调用大模型，解析结构化输出。
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, TypedDict

from agent.llm import LLMClient
from retrieval.hybrid import SearchHit


class GenerationResult(TypedDict):
    """模型生成的结构化结果。"""

    answer: str
    used: list[int]
    confidence: Literal["high", "medium", "low"]


class AnswerGenerator:
    """带材料约束的答案生成器。"""

    def __init__(self, llm: LLMClient, system_prompt_path: Path) -> None:
        """保存模型客户端与系统提示词路径。

        Args:
            llm: 大模型客户端。
            system_prompt_path: 系统提示词文件路径。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def generate(self, query: str, chunks: list[SearchHit]) -> GenerationResult:
        """只依据给定材料生成回答。

        Args:
            query: 用户问题。
            chunks: 检索到的知识块，按编号 [1]..[n] 提供给模型。

        Returns:
            答案正文、实际使用的引用编号与置信度。

        Raises:
            ValueError: query 为空或 chunks 为空。
            RuntimeError: 模型调用失败或输出不是合法 JSON。
        """
        # TODO: 待实现
        raise NotImplementedError
