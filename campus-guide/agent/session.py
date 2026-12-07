# -*- coding: utf-8 -*-
"""内存会话存储：适用于当前单进程演示。"""
from __future__ import annotations

import threading
from typing import TypedDict


class SessionState(TypedDict):
    """一次会话的办事向导状态快照。"""

    session_id: str
    route: str
    matter_id: str | None
    slots: dict[str, str]
    history: list[dict[str, str]]
    current_slot: str | None
    status: str


class InMemorySessionStore:
    """线程安全的进程内会话状态存储。"""

    def __init__(self) -> None:
        self._states: dict[str, SessionState] = {}
        self._lock = threading.RLock()

    def get(self, session_id: str) -> SessionState | None:
        with self._lock:
            state = self._states.get(session_id)
            return _copy_state(state) if state else None

    def save(self, session_id: str, state: SessionState) -> None:
        with self._lock:
            self._states[session_id] = _copy_state(state)

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._states.pop(session_id, None)


def _copy_state(state: SessionState) -> SessionState:
    return {
        **state,
        "slots": dict(state["slots"]),
        "history": [dict(item) for item in state["history"]],
    }


session_store = InMemorySessionStore()
