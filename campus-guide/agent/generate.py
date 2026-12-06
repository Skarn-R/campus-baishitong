# -*- coding: utf-8 -*-
"""答案生成：材料约束 + 抽取式兜底。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal, TypedDict

from agent.llm import LLMClient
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

【输出格式】只输出 JSON：
{"answer": "回答正文，含 [n] 标注", "used": [1,2], "confidence": "high|medium|low"}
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

    def generate(self, query: str, chunks: list[SearchHit]) -> GenerationResult:
        """只依据给定材料生成回答。"""
        if not query.strip() or not chunks:
            return {
                "answer": "这个我暂时没查到相关规定。建议直接咨询相关部门。",
                "used": [],
                "confidence": "low",
            }
        if self.llm is not None:
            try:
                raw = self.llm.chat(
                    [
                        {"role": "system", "content": self.system_prompt},
                        {
                            "role": "user",
                            "content": f"【材料】\n{self._materials(chunks)}\n\n【用户问题】\n{query}\n\n请只输出 JSON。",
                        },
                    ],
                    temperature=0.2,
                )
                match = re.search(r"\{.*\}", raw, re.S)
                if match:
                    data = json.loads(match.group())
                    answer = str(data.get("answer", "")).strip()
                    used = [int(value) for value in data.get("used", []) if str(value).isdigit()]
                    confidence = data.get("confidence", "medium")
                    if confidence not in ("high", "medium", "low"):
                        confidence = "medium"
                    if answer:
                        return {
                            "answer": answer,
                            "used": used or [1],
                            "confidence": confidence,  # type: ignore[typeddict-item]
                        }
            except Exception:  # noqa: BLE001
                pass
        return self._extractive(query, chunks)
