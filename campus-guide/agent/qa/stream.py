# -*- coding: utf-8 -*-
"""逐句切分与尾注解析。输出片段拼接后等于输入去掉尾注（首尾空白除外）。"""
from __future__ import annotations

import re

from agent.qa.refs import REF_VARIANT, normalize_refs

_TERMINATORS = "。！？!?"
_TAILS = ("【追问】", "【向导】")
_BLOCK = re.compile(r"^\s*(?:\||[-*+]\s|\d+[.、)]\s)")
_UNDECIDED = re.compile(r"^\s*(?:\d+[.、)]?|[-*+])?\s*$")
_FOLLOWUP_SPLIT = re.compile(r"[｜|]")


class SentenceStream:
    def __init__(self) -> None:
        self._buf = ""
        self._lead = ""  # 句间空白与换行，并入下一句，保持 Markdown 结构
        self.followups: list[str] = []
        self.guide_id: str | None = None

    def feed(self, text: str) -> list[str]:
        self._buf += text
        return self._drain(final=False)

    def flush(self) -> list[str]:
        out = self._drain(final=True)
        self._buf = ""
        return out

    # -- 内部 --
    def _emit(self, piece: str, out: list[str]) -> None:
        # 只在产出完整片段时规范化出处，避免流式拆分时处理半截变体
        piece = self._lead + normalize_refs(piece)
        if piece.strip():
            self._lead = ""
            out.append(piece)
        else:
            self._lead = piece

    @staticmethod
    def _marker_at(line: str) -> int:
        """行内最早出现的尾注标记位置，没有则返回 -1。"""
        found = [i for i in (line.find(t) for t in _TAILS) if i >= 0]
        return min(found) if found else -1

    @staticmethod
    def _partial_marker(line: str) -> int:
        """行尾可能构成尾注标记前缀的字符数（不含完整标记）。"""
        for size in (3, 2, 1):
            if any(line.endswith(t[:size]) for t in _TAILS):
                return size
        return 0

    def _kind(self, line: str, closed: bool) -> str:
        body = line.lstrip()
        if body.startswith(_TAILS):
            return "tail"
        if not closed:
            probe = body.rstrip("\n")
            if probe and len(probe) < 4 and any(t.startswith(probe) for t in _TAILS):
                return "hold"
            if _UNDECIDED.match(line):
                return "hold"
        if _BLOCK.match(line):
            return "block"
        return "text"

    def _parse_tail(self, line: str) -> None:
        body = line.strip()
        if body.startswith("【追问】"):
            for part in _FOLLOWUP_SPLIT.split(body[4:]):
                part = part.strip()
                if part and len(self.followups) < 3:
                    self.followups.append(part[:60])
        else:
            value = body[4:].strip().strip("`'\"")
            token = value.split()[0] if value.split() else ""
            if token:
                self.guide_id = token[:64]

    def _cut(self, line: str, closed: bool) -> tuple[list[str], int]:
        """切出行内完整句子，返回 (句子, 已消耗长度)。"""
        pieces: list[str] = []
        start = i = 0
        n = len(line)
        while i < n:
            ch = line[i]
            if ch == "[":
                end = line.find("]", i)
                if end < 0:
                    if not closed:
                        return pieces, start
                    i += 1
                else:
                    i = end + 1
                continue
            if ch not in _TERMINATORS:
                i += 1
                continue
            j = i + 1
            while j < n:
                if line[j] in _TERMINATORS:
                    j += 1
                elif line[j] in "[【":
                    m = REF_VARIANT.match(line, j)
                    close = "]" if line[j] == "[" else "】"
                    if m:
                        j = m.end()
                    elif close not in line[j:] and not closed:
                        return pieces, start
                    else:
                        break
                else:
                    break
            if j >= n and not closed:
                return pieces, start  # 后面可能还有引用
            pieces.append(line[start:j])
            start = i = j
        if closed and start < n:
            pieces.append(line[start:])
            start = n
        return pieces, start

    def _drain(self, final: bool) -> list[str]:
        out: list[str] = []
        while self._buf:
            nl = self._buf.find("\n")
            closed = nl >= 0 or final
            line = self._buf[:nl + 1] if nl >= 0 else self._buf
            # 尾注标记出现在行中：标记之前按正文处理，标记起的部分留待下一轮按尾注解析
            cut_at = self._marker_at(line)
            if cut_at > 0 and line[:cut_at].strip():
                head = line[:cut_at]
                if _BLOCK.match(head):
                    self._emit(head, out)
                else:
                    for piece in self._cut(head, True)[0]:
                        self._emit(piece, out)
                self._buf = self._buf[cut_at:]
                continue
            kind = self._kind(line, closed)
            if kind == "hold" and not final:
                break
            if kind == "tail":
                if not closed:
                    break
                self._parse_tail(line)
                self._buf = self._buf[len(line):]
            elif kind in {"block", "hold"}:
                if not closed:
                    break
                self._emit(line, out)
                self._buf = self._buf[len(line):]
            else:
                if not closed:
                    # 行尾若可能是尾注标记的前缀（如单独到达的“【”），暂缓切分
                    line = line[:len(line) - self._partial_marker(line)]
                pieces, used = self._cut(line, closed)
                for piece in pieces:
                    self._emit(piece, out)
                self._buf = self._buf[used:]
                if used == 0:
                    break
        return out
