"""跟踪本进程的可取消问答，不保留用户问题或答案。"""
from __future__ import annotations

import asyncio
import secrets
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal

_FINISHED_TTL = 120
_MAX_FINISHED = 512


@dataclass
class AskStream:
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    cancelled: asyncio.Event = field(default_factory=asyncio.Event)
    finished: bool = False
    result_status: str | None = None


class AskStreams:
    def __init__(self) -> None:
        self._active: dict[str, AskStream] = {}
        self._finished: dict[str, tuple[float, str, bool]] = {}

    def _prune(self) -> None:
        now = time.monotonic()
        while self._finished:
            oldest, (expires, _, _) = next(iter(self._finished.items()))
            if expires > now and len(self._finished) <= _MAX_FINISHED:
                break
            self._finished.pop(oldest)

    @contextmanager
    def track(self) -> Iterator[AskStream]:
        stream = AskStream()
        self._active[stream.request_id] = stream
        try:
            yield stream
        finally:
            self._active.pop(stream.request_id)
            self._finished[stream.request_id] = (
                time.monotonic() + _FINISHED_TTL, stream.token, stream.cancelled.is_set(),
            )
            self._prune()

    def cancel(self, request_id: str, token: str) -> Literal["cancelling", "finished"] | None:
        self._prune()
        active = self._active.get(request_id)
        if active is not None:
            if not secrets.compare_digest(active.token.encode(), token.encode()):
                return None
            if active.finished:
                return "finished"
            active.cancelled.set()
            return "cancelling"
        finished = self._finished.get(request_id)
        if finished and secrets.compare_digest(finished[1].encode(), token.encode()):
            return "cancelling" if finished[2] else "finished"
        return None
