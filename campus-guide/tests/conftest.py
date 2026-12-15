# -*- coding: utf-8 -*-
"""测试全局配置：隔离环境变量与真实知识库，确保断网可跑、不烧 API 额度。"""
from __future__ import annotations

import os
import tempfile

import pytest

# 日志写临时目录，避免污染项目 logs/
os.environ.setdefault(
    "LOG_DIR", os.path.join(tempfile.gettempdir(), "campus-guide-test-logs")
)


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """每个测试用例独立运行：清空 DeepSeek Key，避免意外调用付费 API。

    需要真实 Key 的集成测试应显式 ``monkeypatch.setenv("DEEPSEEK_API_KEY", real_key)``
    并打上 ``@pytest.mark.integration`` 标记后排除在 CI 之外。
    """
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    monkeypatch.setenv("KB_DATABASE_PATH", str(tmp_path / "knowledge.sqlite3"))
    monkeypatch.setenv("KB_ORIGINAL_DIR", str(tmp_path / "originals"))
    monkeypatch.setenv("KB_VECTOR_DIR", str(tmp_path / "vectors"))
