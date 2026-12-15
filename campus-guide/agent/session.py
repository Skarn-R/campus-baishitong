"""单进程向导会话。锁只覆盖状态转换，不跨网络请求持有。"""
from __future__ import annotations

import asyncio
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import uuid4

from agent.sop.models import GuideStep, Matter

SESSION_TTL = 30 * 60


@dataclass
class SessionState:
    matter: Matter
    session_id: str = field(default_factory=lambda: uuid4().hex)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    answers: dict[str, str] = field(default_factory=dict)
    revision: int = 0
    status: str = "active"
    updated: float = field(default_factory=time.monotonic)
    generation_id: str | None = None
    cancel_stream: Callable[[], None] | None = None

    @property
    def current(self) -> GuideStep | None:
        return next((step for step in self.matter.steps if step.id not in self.answers), None)

    def advance(self, action: str, value: str | list[str], step_id: str | None) -> None:
        if self.status == "generating":
            raise RuntimeError("请先停止生成")
        if action == "regenerate":
            if self.current:
                raise RuntimeError("请先完成信息收集")
        elif action == "restart":
            self.answers.clear()
        elif action == "back":
            if self.answers:
                self.answers.popitem()
        else:
            step = self.current
            if not step or step_id != step.id:
                raise RuntimeError("当前问题已改变，请刷新")
            self.answers[step.id] = step.answer(value)
        self.revision += 1
        self.status = "active" if self.current else "ready"
        self.generation_id = None if self.current else uuid4().hex

    def close(self) -> None:
        if self.cancel_stream:
            self.cancel_stream()
            self.cancel_stream = None
        self.status = "cancelled"
        self.answers.clear()


class InMemorySessionStore:
    def __init__(self) -> None:
        self._states: dict[str, SessionState] = {}
        self.lock = threading.RLock()

    def start(self, matter: Matter) -> SessionState:
        with self.lock:
            self.expire()
            state = SessionState(matter)
            self._states[state.session_id] = state
            return state

    @contextmanager
    def access(self, key: str, token: str, *, touch: bool = True) -> Iterator[SessionState]:
        with self.lock:
            state = self._states.get(key)
            if not state or not secrets.compare_digest(state.token.encode(), token.encode()):
                raise KeyError(key)
            if time.monotonic() - state.updated >= SESSION_TTL:
                self.delete(key)
                raise KeyError(key)
            if touch:
                state.updated = time.monotonic()
            yield state

    def delete(self, key: str) -> None:
        with self.lock:
            if state := self._states.pop(key, None):
                state.close()

    def remove_matter(self, matter_id: str) -> None:
        with self.lock:
            for key, state in list(self._states.items()):
                if state.matter.id == matter_id:
                    self.delete(key)

    def expire(self, *, all_sessions: bool = False) -> None:
        with self.lock:
            now = time.monotonic()
            for key, state in list(self._states.items()):
                if all_sessions or now - state.updated >= SESSION_TTL:
                    self.delete(key)

    async def cleanup(self) -> None:
        while True:
            await asyncio.sleep(60)
            self.expire()


session_store = InMemorySessionStore()
