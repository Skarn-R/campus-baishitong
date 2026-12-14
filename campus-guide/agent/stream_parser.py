"""按事项标记增量解析完整事实句。"""
from __future__ import annotations

import re

_MARKER = re.compile(r"<(/?)(t[\w-]*)>")
_MARKER_PREFIX = re.compile(r"<(?:/?(?:t[\w-]*)?)?$")
_END = re.compile(r"[。！？!?]")
_REF = re.compile(r"\[\d+\]")
_REF_PREFIX = re.compile(r"\[\d*$")
_MAX_BUFFER = 8192


class SectionSentenceParser:
    """保留未收全的标记和出处，仅输出归属明确的完整句。"""

    def __init__(self, task_ids: list[str]) -> None:
        self._task_ids = set(task_ids)
        self._implicit = task_ids[0] if len(task_ids) == 1 else None
        self._seen: set[str] = set()
        self._current: str | None = None
        self._buffer = ""
        self.incomplete = False

    def feed(self, piece: str, *, final: bool = False) -> list[tuple[str, str]]:
        self._buffer += piece
        result: list[tuple[str, str]] = []
        while marker := _MARKER.search(self._buffer):
            self._consume(marker.start(), result, boundary=True)
            self._buffer = self._buffer[marker.end():]
            closing, task_id = marker.groups()
            if closing and task_id == self._current:
                self._current = None
            elif closing or task_id not in self._task_ids or task_id in self._seen:
                self.incomplete = True
                self._current = None
            else:
                self._current = task_id
                self._seen.add(task_id)
            self._implicit = None

        prefix = _MARKER_PREFIX.search(self._buffer)
        end = prefix.start() if prefix else len(self._buffer)
        consumed = self._consume(end, result, boundary=final or prefix is not None)
        self._buffer = self._buffer[consumed:]
        if final:
            self.incomplete |= bool(self._buffer.strip())
            self._buffer = ""
        elif len(self._buffer) > _MAX_BUFFER:
            self.incomplete = True
            self._buffer = ""
            self._current = self._implicit = None
        return result

    def _consume(
        self, end: int, result: list[tuple[str, str]], *, boundary: bool,
    ) -> int:
        text = self._buffer[:end]
        if self._current is None and self._implicit and text.strip():
            self._current = self._implicit
            self._seen.add(self._implicit)
            self._implicit = None
        if self._current is None:
            self.incomplete |= bool(text.strip())
            return end

        start = 0
        while punctuation := _END.search(text, start):
            stop = punctuation.end()
            has_prefix_ref = bool(re.search(r"\[\d+\]\s*$", text[start:punctuation.start()]))
            suffix = text[stop:].lstrip()
            while ref := _REF.match(suffix):
                stop += len(text[stop:]) - len(suffix) + ref.end()
                suffix = text[stop:].lstrip()
            if not boundary and (
                (not suffix and not has_prefix_ref) or _REF_PREFIX.fullmatch(suffix)
            ):
                break
            sentence = text[start:stop].strip()
            if len(sentence) <= _MAX_BUFFER:
                result.append((self._current, sentence))
            else:
                self.incomplete = True
            start = stop
        if boundary:
            self.incomplete |= bool(text[start:].strip())
            return end
        return start
