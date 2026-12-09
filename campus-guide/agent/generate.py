# -*- coding: utf-8 -*-
"""答案生成：材料约束 + 抽取式兜底。"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Literal, TypedDict

import config
from agent.llm import ChatMessage, LLMClient

logger = logging.getLogger("campus_guide")
from retrieval.hybrid import SearchHit
from retrieval.text import split_sentences, tokenize

_DEFAULT_PROMPT = """你是“校园百事通”，桂电南宁研究院的校园事务助手，说话像一个热心的学长：
简短、具体、不绕弯子，用“你”称呼同学。

【铁律】
1. 只能依据【材料】里的内容回答，不得用你的常识补充任何事实。
2. 每一个事实性陈述后面必须标注来源编号，如 [1]；一句话有多个事实就标多个。
3. 材料里没有答案时，直接说“这个我暂时没查到相关规定”，并建议去问哪个部门。
4. 材料之间冲突时，采用更新（生效日期更晚）的那份，并说明“以新版为准”。
5. 全文控制在 200 字以内；步骤类可以用 1. 2. 3. 罗列。

【输出格式】直接输出回答正文，不要输出 JSON 或任何解释，正文里用 [n] 标注来源编号。
"""


class GenerationResult(TypedDict):
    """模型生成的结构化结果。"""

    answer: str
    used: list[int]
    confidence: Literal["high", "medium", "low"]


class AnswerGenerator:
    """带材料约束的答案生成器。"""

    def __init__(self, llm: LLMClient | None, system_prompt_path: Path) -> None:
        """保存模型客户端与系统提示词。"""
        self.llm = llm
        if system_prompt_path.exists():
            self.system_prompt = system_prompt_path.read_text(encoding="utf-8")
        else:
            self.system_prompt = _DEFAULT_PROMPT

    def _materials(self, chunks: list[SearchHit]) -> str:
        lines: list[str] = []
        for index, chunk in enumerate(chunks, 1):
            location = f"第 {chunk['page']} 页" if chunk.get("page") else "原文"
            header = f"《{chunk.get('doc_title', '')}》{location}"
            if chunk.get("section_path"):
                header += f"｜{chunk['section_path']}"
            lines.append(f"[{index}] {header}\n{chunk.get('text', '')[:800]}")
        return "\n\n".join(lines)

    def _extractive(self, query: str, chunks: list[SearchHit]) -> GenerationResult:
        query_tokens = set(tokenize(query))
        candidates: list[tuple[int, int, int, str]] = []
        for index, chunk in enumerate(chunks[:3], 1):
            for sentence in split_sentences(chunk.get("text", "")):
                sentence = sentence.strip()
                if len(sentence) < 12 or len(sentence) > 170:
                    continue
                if not re.search(r"[。！？；，]", sentence) and len(sentence) < 26:
                    continue
                if re.match(r"^(第[一二三四五六七八九十百]+[条章]|[一二三四五六七八九十]+、)", sentence) and len(sentence) < 22:
                    continue
                hits = len(query_tokens & set(tokenize(sentence)))
                if hits:
                    candidates.append((hits, len(sentence), index, sentence))
        if not candidates:
            return {
                "answer": "这个我暂时没查到相关规定。建议直接咨询相关部门，或换一个说法再问一次。",
                "used": [],
                "confidence": "low",
            }
        candidates.sort(key=lambda item: (-item[0], -item[1]))
        picked: list[tuple[int, str]] = []
        seen: list[set[str]] = []
        best_hits = candidates[0][0]
        for hits, _, index, sentence in candidates:
            need = 2 if best_hits >= 2 else 1
            if hits < need:
                continue
            tokens = set(tokenize(sentence))
            if any(len(tokens & previous) / max(1, min(len(tokens), len(previous))) > 0.7 for previous in seen):
                continue
            seen.append(tokens)
            picked.append((index, sentence.rstrip("。；！？")))
            if len(picked) == 3:
                break
        if not picked:
            return {
                "answer": "这个我暂时没查到相关规定。建议直接咨询相关部门，或换一个说法再问一次。",
                "used": [],
                "confidence": "low",
            }
        if len(picked) == 1:
            index, sentence = picked[0]
            return {
                "answer": f"我查到这条：{sentence} [{index}]。",
                "used": [index],
                "confidence": "medium",
            }
        body = "".join(f"{position}. {sentence} [{index}]\n" for position, (index, sentence) in enumerate(picked, 1))
        confidence = "high" if best_hits >= 2 and len(picked) >= 2 else "medium"
        return {
            "answer": "我查到这些内容：\n" + body.rstrip(),
            "used": sorted({index for index, _ in picked}),
            "confidence": confidence,
        }

    def _messages(self, query: str, chunks: list[SearchHit]) -> list[ChatMessage]:
        return [
            {"role": "system", "content": self.system_prompt},
            {
                "role": "user",
                "content": f"【材料】\n{self._materials(chunks)}\n\n【用户问题】\n{query}\n\n请直接输出回答正文。",
            },
        ]

    def _direct_messages(self, query: str) -> list[ChatMessage]:
        """无语料直答的提示词，仅用于评测中的“无检索直答”对照组。"""
        return [
            {
                "role": "system",
                "content": "你是一个通用助手。请直接回答用户问题，不要引用材料编号，也不要提及材料。",
            },
            {"role": "user", "content": query},
        ]

    def stream(self, query: str, chunks: list[SearchHit], allow_empty: bool = False) -> "StreamedAnswer":
        """流式生成回答；迭代得到文本片段，迭代结束后读取 result。

        Args:
            query: 用户问题。
            chunks: 检索到的材料。
            allow_empty: 为 True 时即使没有材料也让模型直接作答，
                仅用于评测中的“无检索直答”对照组。
        """
        return StreamedAnswer(self, query, chunks, allow_empty=allow_empty)

    def generate(self, query: str, chunks: list[SearchHit], allow_empty: bool = False) -> GenerationResult:
        """只依据给定材料生成回答（一次性返回）。"""
        streamed = self.stream(query, chunks, allow_empty=allow_empty)
        for _ in streamed:
            pass
        return streamed.result


def cited_indices(answer: str) -> list[int]:
    """提取回答里出现过的 [n] 编号。"""
    return sorted({int(value) for value in re.findall(r"\[(\d+)\]", answer)})


class StreamedAnswer:
    """一次流式生成：可迭代得到文本片段，结束后 result 为完整结果。

    模型只输出纯文本，置信度不由模型给出：
    走模型时 confidence 为 None，由调用方按引用校验结果计算；
    走抽取式兜底时沿用抽取式给出的置信度。
    """

    def __init__(
        self,
        generator: AnswerGenerator,
        query: str,
        chunks: list[SearchHit],
        allow_empty: bool = False,
    ) -> None:
        self._generator = generator
        self._query = query
        self._chunks = chunks
        self._allow_empty = allow_empty
        self.result: GenerationResult = {"answer": "", "used": [], "confidence": "low"}
        self.from_llm = False
        self.truncated = False

    def __iter__(self):  # noqa: D105
        generator = self._generator
        if not self._query.strip() or (not self._chunks and not self._allow_empty):
            self.result = {
                "answer": "这个我暂时没查到相关规定。建议直接咨询相关部门。",
                "used": [],
                "confidence": "low",
            }
            yield self.result["answer"]
            return
        parts: list[str] = []
        if generator.llm is not None:
            finished = False
            try:
                messages = (
                    generator._messages(self._query, self._chunks)
                    if self._chunks
                    else generator._direct_messages(self._query)
                )
                for piece in generator.llm.chat_stream(
                    messages, temperature=config.llm_temperature()
                ):
                    parts.append(piece)
                    yield piece
                finished = True
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    '{"event": "llm_failed_fallback", "fallback": "extractive", "error": "%s", "detail": "%s"}',
                    type(exc).__name__,
                    str(exc).replace('"', "'")[:200],
                )
            answer = "".join(parts).strip()
            if finished and answer:
                self.from_llm = True
                self.result = {
                    "answer": answer,
                    "used": cited_indices(answer) or [1],
                    "confidence": "medium",
                }
                return
            elif answer:
                # 断流：有内容但未正常结束，标记为截断、低置信度
                self.from_llm = True
                self.truncated = True
                self.result = {
                    "answer": answer + "\n\n（回答中断，请重试）",
                    "used": cited_indices(answer) or [1],
                    "confidence": "low",
                }
                return
        fallback = generator._extractive(self._query, self._chunks)
        self.result = fallback
        yield fallback["answer"]
