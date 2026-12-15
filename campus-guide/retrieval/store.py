# -*- coding: utf-8 -*-
"""Chroma 客户端与集合工厂。"""
from __future__ import annotations

from pathlib import Path

import chromadb
from chromadb.config import Settings

import config


def create_chroma_client(
    vector_store_dir: str | Path | None = None,
) -> chromadb.ClientAPI:
    """创建 Chroma 持久化客户端。"""
    path = Path(vector_store_dir) if vector_store_dir is not None else config.kb_vector_dir()
    try:
        path.mkdir(parents=True, exist_ok=True)
        return chromadb.PersistentClient(
            path=str(path),
            settings=Settings(anonymized_telemetry=False),
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Chroma 初始化失败：{path}") from exc
