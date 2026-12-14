# -*- coding: utf-8 -*-
"""办事向导槽位状态机。"""
from __future__ import annotations

from pathlib import Path
from typing import NotRequired, TypedDict

import yaml

from agent.session import SessionState


class SlotSpec(TypedDict):
    key: str
    ask: str
    options: NotRequired[list[str]]


class MaterialSpec(TypedDict):
    item: str
    where: str


class MatterSpec(TypedDict):
    id: str
    name: str
    description: str
    aliases: list[str]
    search_terms: dict[str, str]
    slots: list[SlotSpec]
    steps: list[str]
    materials: list[MaterialSpec]
    deadline: str
    office: str
    phone: str
    tips: list[str]
    source_title: str
    draft_notice: str


class ChecklistItem(TypedDict):
    item: str
    where: str
    done: bool


class SOPTurn(TypedDict):
    matter_id: str
    matter_name: str
    ask: str | None
    current_slot: str | None
    missing_slots: list[str]
    checklist: list[ChecklistItem]
    steps: list[str]
    office: str
    deadline: str
    done: bool
    draft_notice: str


class SOPEngine:
    """读取 YAML 配置并驱动多轮槽位追问。"""

    def __init__(self, matters_dir: Path) -> None:
        self.matters_dir = matters_dir
        self._matters: dict[str, MatterSpec] = {}
        for path in sorted(matters_dir.glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            matter = self._validate(data, path)
            if matter["id"] in self._matters:
                raise ValueError(f"事项 ID 重复：{matter['id']}")
            self._matters[matter["id"]] = matter

    @staticmethod
    def _validate(data: dict, path: Path) -> MatterSpec:
        required = ("id", "name", "aliases", "slots", "steps", "materials")
        missing = [key for key in required if key not in data]
        if missing:
            raise ValueError(f"{path.name} 缺少字段：{', '.join(missing)}")
        slot_keys = [slot.get("key") for slot in data["slots"]]
        if len(slot_keys) != len(set(slot_keys)):
            raise ValueError(f"{path.name} 槽位 key 重复")
        for slot in data["slots"]:
            if not slot.get("key") or not slot.get("ask"):
                raise ValueError(f"{path.name} 槽位必须包含 key 和 ask")
        terms = data.get("search_terms", {})
        if not isinstance(terms, dict) or any(
            not isinstance(value, str) or not 1 <= len(value.strip()) <= 100 for value in terms.values()
        ):
            raise ValueError(f"{path.name} 的 search_terms 应为字段到短检索词的映射")
        return {
            "id": str(data["id"]),
            "search_terms": terms,
            "name": str(data["name"]),
            "description": str(data.get("description") or ""),
            "aliases": [str(item) for item in data["aliases"]],
            "slots": data["slots"],
            "steps": [str(item) for item in data["steps"]],
            "materials": data["materials"],
            "deadline": str(data.get("deadline") or "资料未提供"),
            "office": str(data.get("office") or "资料未提供"),
            "phone": str(data.get("phone") or "资料未提供"),
            "tips": [str(item) for item in data.get("tips", [])],
            "source_title": str(data.get("source_title") or "示例资料"),
            "draft_notice": str(data.get("draft_notice") or "示例资料草稿，非学校正式规定，请以学校最新通知为准。"),
        }

    def list_matters(self) -> list[MatterSpec]:
        return list(self._matters.values())

    def get(self, matter_id: str) -> MatterSpec:
        try:
            return self._matters[matter_id]
        except KeyError as exc:
            raise KeyError("事项不存在") from exc

    def find(self, query: str) -> MatterSpec | None:
        text = query.strip().casefold()
        if not text:
            return None
        candidates = sorted(self._matters.values(), key=lambda item: len(item["name"]), reverse=True)
        return next((item for item in candidates if any(alias.casefold() in text for alias in [item["name"], *item["aliases"]])), None)

    def matches(self, query: str) -> list[MatterSpec]:
        """按首次提及顺序列出各事项，同一事项的多个别名只计一次。"""
        text = query.casefold()
        found = []
        for item in self._matters.values():
            positions = [text.find(name.casefold()) for name in [item["name"], *item["aliases"]] if name]
            first = min((i for i in positions if i >= 0), default=-1)
            if first >= 0:
                found.append((first, item))
        return [item for _, item in sorted(found, key=lambda pair: pair[0])]

    def start(self, matter_id: str) -> SOPTurn:
        matter = self.get(matter_id)
        state: SessionState = {
            "session_id": "", "route": "procedure", "matter_id": matter_id,
            "slots": {}, "history": [], "current_slot": None, "status": "active",
        }
        return self._turn(matter, state)

    def step(self, state: SessionState, slot: str, value: str) -> SOPTurn:
        matter_id = state.get("matter_id")
        if not matter_id:
            raise ValueError("会话没有关联事项")
        matter = self.get(matter_id)
        specs = {item["key"]: item for item in matter["slots"]}
        if slot not in specs:
            raise KeyError(f"无效槽位：{slot}")
        value = value.strip()
        if not value:
            raise ValueError("回答不能为空")
        options = specs[slot].get("options")
        if options and value not in options:
            raise ValueError(f"请从以下选项中回答：{'、'.join(options)}")
        state["slots"][slot] = value
        state["history"].append({"slot": slot, "value": value})
        return self._turn(matter, state)

    def back(self, state: SessionState) -> SOPTurn:
        """撤销最近一次槽位回答，重新询问该槽位。"""
        if state["history"]:
            last = state["history"].pop()
            state["slots"].pop(last["slot"], None)
        return self._turn(self.get(state["matter_id"] or ""), state)

    def _turn(self, matter: MatterSpec, state: SessionState) -> SOPTurn:
        missing = [slot["key"] for slot in matter["slots"] if not state["slots"].get(slot["key"])]
        current = missing[0] if missing else None
        state["current_slot"] = current
        return {
            "matter_id": matter["id"], "matter_name": matter["name"],
            "ask": next((slot["ask"] for slot in matter["slots"] if slot["key"] == current), None),
            "current_slot": current, "missing_slots": missing,
            "checklist": [{"item": item["item"], "where": str(item.get("where") or "资料未提供"), "done": False} for item in matter["materials"]] if not missing else [],
            "steps": matter["steps"] if not missing else [],
            "office": matter["office"] if not missing else "",
            "deadline": matter["deadline"] if not missing else "",
            "done": not missing, "draft_notice": matter["draft_notice"],
        }
