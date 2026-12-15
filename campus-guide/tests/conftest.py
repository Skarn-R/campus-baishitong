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


@pytest.fixture
def guide_catalog(monkeypatch):
    """仅在相应回归测试的临时库中创建已发布事项。"""
    from agent.api import common
    from agent.knowledge.service import KnowledgeService
    from agent.sop.models import MatterConfig
    from agent.sop.repository import MatterRepository

    service = KnowledgeService.from_config()
    monkeypatch.setattr(common, "_KNOWLEDGE", service)
    repository = MatterRepository(service.database)
    try:
        for key, name, aliases, terms, fields in (
            ("campus_card", "校园卡补办", ["校园卡", "补卡"], [], ["reported_lost"]),
            ("exam_deferment", "缓考申请", ["缓考"], [], ["course", "date", "reason"]),
            ("travel_reimbursement", "差旅费报销", ["出差", "差旅"], ["报销时限"], ["identity", "travel_dates"]),
        ):
            config = MatterConfig(name=name, aliases=aliases, search_keywords=terms, description=name,
                                  question_goal="办理流程", steps=[
                                      {"id": f, "type": "date" if f == "date" else "text", "label": f, "question": f}
                                      for f in fields])
            item = repository.save(config, status="published")
            with service.database.connection(write=True) as db:
                db.execute("UPDATE guide_matters SET id=? WHERE id=?", (key, item.id))
        yield repository
    finally:
        service.close()
