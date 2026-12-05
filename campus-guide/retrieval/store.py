# -*- coding: utf-8 -*-
"""Chroma 客户端工厂。

只负责持久化路径与遥测开关，不包含任何集合或业务数据。
"""
from __future__ import annotations

import os
from pathlib import Path

import chromadb
from chromadb.config import Settings
from dotenv import load_dotenv

_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(_ENV_PATH)

DEFAULT_VECTOR_STORE_DIR = Path("data/chroma")


def create_chroma_client(
    vector_store_dir: str | Path | None = None,
) -> chromadb.ClientAPI:
    """创建 Chroma 持久化客户端。

    Args:
        vector_store_dir: 持久化目录；为空时读取 campus-guide/.env 与环境变量
            VECTOR_STORE_DIR，再为空则使用 data/chroma。

    Returns:
        关闭匿名遥测的 Chroma 客户端。

    Raises:
        RuntimeError: 目录无法创建或客户端初始化失败。
    """
    path = Path(
        vector_store_dir
        or os.environ.get("VECTOR_STORE_DIR")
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
