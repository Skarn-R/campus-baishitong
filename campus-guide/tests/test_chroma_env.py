# -*- coding: utf-8 -*-
"""Chroma 环境测试：只验证客户端与目录，不写入任何业务数据。"""
from __future__ import annotations

from pathlib import Path

from retrieval.store import create_chroma_client


def test_create_chroma_client(tmp_path: Path) -> None:
    """客户端应能创建持久化目录并列出空集合。"""
    store_dir = tmp_path / "chroma"
    client = create_chroma_client(store_dir)
    assert store_dir.exists()
    assert client.list_collections() == []
