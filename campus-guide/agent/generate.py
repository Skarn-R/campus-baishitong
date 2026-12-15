# -*- coding: utf-8 -*-
"""答案生成：材料约束 + 抽取式兜底。"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Literal, TypedDict

import config
from agent.llm import ChatMessage, LLMClient
from retrieval.hybrid import SearchHit
from retrieval.text import split_sentences, tokenize

logger = logging.getLogger("campus_guide")

_DEFAULT_PROMPT = """你是“校园百事通”，桂电南宁研究院的校园事务助手，说话像一个热心的学长：
简短、具体、不绕弯子，用“你”称呼同学。

【铁律】
1. 只能依据【材料】里的内容回答，不得用常识、经验或猜测补充任何事实。
2. 先直接回答【用户问题】本身；只回答被问到的要点，不主动扩展其他流程、提醒、地点、时间或材料。
3. 每个事实句末必须标注能直接支持该句的材料编号，如 [1]。同一句包含多个事实时，分别确认出处；不得用无关材料编号装饰回答。
4. 先识别问题要求的具体字段（如金额、日期、审批人或材料清单）；材料只提到相关主题但没有明确给出所问字段时，必须拒答，不得用相关流程或条件代替答案。
5. 材料未提供答案、检索结果明显无关，或只能靠推测得出答案时，必须明确说“这个我暂时没查到相关规定”，不得给猜测性答案；可简短建议咨询相关部门。若材料可能相关但问题指代不清，可在这句之后追加一个简短澄清问题，不能把澄清写成已知答案。
6. 材料之间冲突时，优先采用生效日期较晚的材料，并说明“以新版为准”。
7. 办事流程问题按“结论 → 必要步骤 → 必要材料”回答；只列解决问题所需内容。
8. 全文通常不超过 120 字；多步骤问题可适当延长，但不得添加无关事实。
9. 不要输出“根据您提供的材料”这类书面语，也不要说“作为 AI”。

【输出格式】直接输出回答正文，不要输出 JSON、标题、前后缀或任何解释，正文里用 [n] 标注来源编号。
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

    def _extractive(
        self,
        query: str,
        chunks: list[SearchHit],
        missing_subqueries: list[str] | None = None,
        require_citations: bool = True,
    ) -> GenerationResult:
        query_tokens = set(tokenize(query))
        if missing_subqueries:
            return {
                "answer": "这个我暂时没查到相关规定。建议直接咨询相关部门，或换一个说法再问一次。",
                "used": [],
                "confidence": "low",
            }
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
                sentence_tokens = set(tokenize(sentence))
                hits = len(query_tokens & sentence_tokens)
                if hits >= 2 and hits / max(1, len(query_tokens)) >= 0.55:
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
            answer = f"我查到这条：{sentence} [{index}]。" if require_citations else sentence + "。"
            return {
                "answer": answer,
                "used": [index],
                "confidence": "medium",
            }
        body = "".join(
            f"{position}. {sentence} [{index}]\n" if require_citations else f"{position}. {sentence}\n"
            for position, (index, sentence) in enumerate(picked, 1)
        )
        confidence = "high" if best_hits >= 2 and len(picked) >= 2 else "medium"
        return {
            "answer": "我查到这些内容：\n" + body.rstrip(),
            "used": sorted({index for index, _ in picked}),
            "confidence": confidence,
        }

    def _extract_sections(
        self, chunks: list[SearchHit], sources: list[dict[str, object]], require_citations: bool,
    ) -> GenerationResult:
        """模型不可用时逐项抽取，未查到的项不影响其他项。"""
        by_id = {chunk["chunk_id"]: i for i, chunk in enumerate(chunks, 1)}
        sections: list[str] = []
        used: set[int] = set()
        for item in sources:
            question = str(item["query"])
            ids = item.get("chunk_ids")
            indices = [by_id[key] for key in ids if key in by_id] if isinstance(ids, list) else []
            result = self._extractive(question, [chunks[i - 1] for i in indices], require_citations=require_citations)
            numbering = {i: indices[i - 1] for i in result["used"]}
            used.update(numbering.values())
            text = result["answer"]
            if require_citations:
                text = re.sub(r"\[(\d+)\]", lambda m: f"[{numbering[int(m[1])]}]" if int(m[1]) in numbering else "", text)
            sections.append(f"{len(sections) + 1}. {text}")
        return {"answer": "\n\n".join(sections), "used": sorted(used), "confidence": "medium" if used else "low"}

    def _messages(
        self,
        query: str,
        chunks: list[SearchHit],
        subqueries: list[str] | None = None,
        missing_subqueries: list[str] | None = None,
        require_citations: bool = True,
        subquery_sources: list[dict[str, object]] | None = None,
    ) -> list[ChatMessage]:
        retrieval_note = ""
        if subqueries and len(subqueries) > 1:
            retrieval_note = f"\n\n【检索拆分】\n已分别检索：{'；'.join(subqueries)}。请按原顺序逐项回答，每项只使用对应子问题的材料；某项材料不足时只对该项明确拒答，不要把其他子问题的材料用于补答。"
            retrieval_note += "每个子问题独占一段，段首先写简短事项名称和冒号。对缺少依据的事项只写该事项名称和‘这个我暂时没查到相关规定’，不附编号，不省略任何一项。"
            if require_citations:
                retrieval_note += "每项中的事实句分别在句号前标注出处，不跨段共用。"
            if missing_subqueries:
                retrieval_note += f"以下子问题未检索到足够依据，必须对这些子问题明确说明暂未查到，不得猜测：{'；'.join(missing_subqueries)}。"
            if subquery_sources:
                citation_indices = {chunk["chunk_id"]: index for index, chunk in enumerate(chunks, 1)}
                evidence_lines = []
                for item in subquery_sources:
                    refs = [citation_indices[chunk_id] for chunk_id in item["chunk_ids"] if chunk_id in citation_indices]
                    evidence = "、".join(f"[{index}]" for index in refs) if refs else "无足够材料"
                    evidence_lines.append(f"- {item['query']}：{evidence}")
                retrieval_note += "\n各子问题对应的证据范围：\n" + "\n".join(evidence_lines)
        system_prompt = self.system_prompt
        if not require_citations:
            lines = []
            for line in system_prompt.splitlines():
                if line.startswith("3."):
                    lines.append("3. 只依据材料回答，不输出来源编号或引用标记。")
                elif line.startswith("【输出格式】"):
                    lines.append("【输出格式】直接输出回答正文，不要输出 JSON、标题、前后缀或任何解释。")
                else:
                    lines.append(line)
            system_prompt = "\n".join(lines)
        return [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": f"【材料】\n{self._materials(chunks)}\n\n【用户问题】\n{query}{retrieval_note}\n\n请直接输出回答正文。",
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

    def stream(
        self,
        query: str,
        chunks: list[SearchHit],
        allow_empty: bool = False,
        subqueries: list[str] | None = None,
        missing_subqueries: list[str] | None = None,
        require_citations: bool = True,
        subquery_sources: list[dict[str, object]] | None = None,
    ) -> "StreamedAnswer":
        """流式生成回答；迭代得到文本片段，迭代结束后读取 result。

        Args:
            query: 用户问题。
            chunks: 检索到的材料。
            allow_empty: 为 True 时即使没有材料也让模型直接作答，
                仅用于评测中的“无检索直答”对照组。
        """
        return StreamedAnswer(
            self,
            query,
            chunks,
            allow_empty=allow_empty,
            subqueries=subqueries,
            missing_subqueries=missing_subqueries,
            require_citations=require_citations,
            subquery_sources=subquery_sources,
        )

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
        subqueries: list[str] | None = None,
        missing_subqueries: list[str] | None = None,
        require_citations: bool = True,
        subquery_sources: list[dict[str, object]] | None = None,
    ) -> None:
        self._generator = generator
        self._query = query
        self._chunks = chunks
        self._allow_empty = allow_empty
        self._subqueries = subqueries
        self._missing_subqueries = missing_subqueries
        self._require_citations = require_citations
        self._subquery_sources = subquery_sources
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
                    generator._messages(
                        self._query,
                        self._chunks,
                        subqueries=self._subqueries,
                        missing_subqueries=self._missing_subqueries,
                        require_citations=self._require_citations,
                        subquery_sources=self._subquery_sources,
                    )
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
                    '{"event":"llm_failed_fallback","fallback":"%s","error":"%s"}',
                    "truncated" if "".join(parts).strip() else "extractive",
                    type(exc).__name__,
                )
            answer = "".join(parts).strip()
            if finished and answer:
                self.from_llm = True
                self.result = {
                    "answer": answer,
                    "used": cited_indices(answer),
                    "confidence": "medium",
                }
                return
            elif answer:
                # 断流：有内容但未正常结束，标记为截断、低置信度
                self.from_llm = True
                self.truncated = True
                self.result = {
                    "answer": answer + "\n\n（回答中断，请重试）",
                    "used": cited_indices(answer),
                    "confidence": "low",
                }
                return
        if self._subquery_sources:
            fallback = generator._extract_sections(self._chunks, self._subquery_sources, self._require_citations)
        else:
            fallback = generator._extractive(
                self._query,
                self._chunks,
                missing_subqueries=self._missing_subqueries,
                require_citations=self._require_citations,
            )
        self.result = fallback
        yield fallback["answer"]


_SMART_PROMPT = (Path(__file__).resolve().parents[1] / "prompts/smart_answer.txt").read_text(encoding="utf-8")


class SectionLineParser:
    """旧分段协议按行提交，支持与逐句协议使用同一个异步模型流。"""

    def __init__(self, task_ids: list[str]) -> None:
        self._buffer = ""
        self._task_ids = task_ids

    def feed(self, piece: str, *, final: bool = False) -> list[tuple[str, str]]:
        lines = (self._buffer + piece).split("\n")
        self._buffer = "" if final else lines.pop()
        return [item for line in lines for item in _parse_section(line, self._task_ids)]


def smart_messages(
    generator: AnswerGenerator, query: str, hits: list[SearchHit], tasks: list[dict[str, object]],
) -> list[ChatMessage]:
    from retrieval.document_view import clean

    safe = [dict(h, text=clean(h["text"]), doc_title=clean(h["doc_title"]),
                 section_path=clean(h["section_path"])) for h in hits]
    return [
        {"role": "system", "content": _SMART_PROMPT},
        {"role": "user", "content": json.dumps({
            "question": query, "tasks": tasks, "materials": generator._materials(safe),
        }, ensure_ascii=False)},
    ]


def _parse_section(line: str, task_ids: list[str]) -> Iterator[tuple[str, str]]:
    match = re.fullmatch(r"<(t\d+)>\s*(.+)", line.strip())
    if match:
        task_id, text = match.groups()
        # 部分兼容模型会补齐结束标签，不能将它算作一条无出处的事实。
        yield task_id, text.removesuffix(f"</{task_id}>").strip()
    elif len(task_ids) == 1 and line.strip() and "<t" not in line:
        yield task_ids[0], line.strip()
