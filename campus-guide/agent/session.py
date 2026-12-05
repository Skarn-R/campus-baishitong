# -*- coding: utf-8 -*-
"""会话状态接口。

多轮问答与办事向导需要记住“已经问到哪些槽位、还缺什么”。
存储方式尚未确定，见 TODO.md 第 8 项。
"""
from __future__ import annotations

from typing import Protocol, TypedDict


class SessionState(TypedDict):
    """一次会话的状态快照。"""

    session_id: str
    route: str
    matter_id: str | None
    slots: dict[str, str]
    history: list[dict[str, str]]


class SessionStore(Protocol):
    """会话状态读写契约。

    TODO(待确认): 使用内存、JSON 文件还是 SQLite，见 TODO.md 第 8 项。
    """

    def get(self, session_id: str) -> SessionState | None:
        """读取会话状态。

        Args:
            session_id: 会话标识。

        Returns:
            会话状态；不存在时返回 None。

        Raises:
            RuntimeError: 存储不可用。
        """
        ...

    def save(self, session_id: str, state: SessionState) -> None:
        """写入会话状态。

        Args:
            session_id: 会话标识。
            state: 最新状态快照。

        Returns:
            无。

        Raises:
            RuntimeError: 存储不可用。
        """
        ...

    def delete(self, session_id: str) -> None:
        """删除会话状态。

        Args:
            session_id: 会话标识。

        Returns:
            无。

        Raises:
            RuntimeError: 存储不可用。
        """
        ...
