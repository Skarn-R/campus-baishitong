# -*- coding: utf-8 -*-
"""办事向导状态机。

每个事项有若干槽位；缺哪个问哪个，问齐后生成可勾选清单。
"""
from __future__ import annotations

from pathlib import Path
from typing import NotRequired, TypedDict

from agent.session import SessionState


class SlotSpec(TypedDict):
    """一个待追问的槽位。"""

    key: str
    ask: str
    options: NotRequired[list[str]]


class MaterialSpec(TypedDict):
    """一项办理材料。"""

    item: str
    where: str
    copies: NotRequired[int]


class MatterSpec(TypedDict):
    """一个办事事项的完整配置。"""

    id: str
    name: str
    aliases: list[str]
    slots: list[SlotSpec]
    materials: list[MaterialSpec]
    deadline: str
    office: str
    phone: str
    tips: list[str]


class ChecklistItem(TypedDict):
    """清单卡中的一项材料。"""

    item: str
    where: str
    copies: NotRequired[int]
    done: bool


class SOPTurn(TypedDict):
    """状态机单步输出。"""

    matter_id: str
    ask: str | None
    missing_slots: list[str]
    checklist: list[ChecklistItem]
    done: bool


class SOPEngine:
    """读状态 → 找缺失槽位 → 生成追问 → 更新状态。"""

    def __init__(self, matters_dir: Path) -> None:
        """加载事项配置目录。

        Args:
            matters_dir: YAML 事项配置所在目录。

        Returns:
            无。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def list_matters(self) -> list[MatterSpec]:
        """返回全部已配置事项。

        Returns:
            事项配置列表。

        Raises:
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def start(self, matter_id: str) -> SOPTurn:
        """开始办理一个事项。

        Args:
            matter_id: 事项 ID。

        Returns:
            第一个追问或完整清单。

        Raises:
            KeyError: 事项不存在。
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError

    def step(self, state: SessionState, slot: str, value: str) -> SOPTurn:
        """写入一个槽位并推进状态机。

        Args:
            state: 当前会话状态。
            slot: 槽位键。
            value: 用户提供的值。

        Returns:
            下一个追问或完整清单。

        Raises:
            KeyError: 槽位不存在。
            ValueError: 槽位值非法。
            NotImplementedError: 骨架阶段尚未实现。
        """
        # TODO: 待实现
        raise NotImplementedError
