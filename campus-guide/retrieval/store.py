# -*- coding: utf-8 -*-
"""Chroma 客户端与集合工厂。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings

import config

DEFAULT_VECTOR_STORE_DIR = Path("data/chroma")


def create_chroma_client(
    vector_store_dir: str | Path | None = None,
) -> chromadb.ClientAPI:
    """创建 Chroma 持久化客户端。"""
    path = Path(
        vector_store_dir
        or config.vector_store_dir()
        or DEFAULT_VECTOR_STORE_DIR
    )
    try:
        path.mkdir(parents=True, exist_ok=True)
        return chromadb.PersistentClient(
            path=str(path),
            settings=Settings(anonymized_telemetry=False),
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Chroma 初始化失败：{path}") from exc


def get_or_create_collection(client: Any, name: str = "chunks") -> Any:
    """获取集合，不存在时创建。"""
    try:
        return client.get_collection(name)
    except Exception:  # noqa: BLE001
        return client.create_collection(name)


def reset_collection(client: Any, name: str = "chunks") -> Any:
    """删除并重建集合，用于全量重建索引。"""
    try:
        client.delete_collection(name)
    except Exception:  # noqa: BLE001
        pass
    return client.create_collection(name)
