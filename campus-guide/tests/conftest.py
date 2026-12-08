# -*- coding: utf-8 -*-
"""测试全局配置：把日志写到临时目录，避免污染项目 logs/。"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault(
    "LOG_DIR", os.path.join(tempfile.gettempdir(), "campus-guide-test-logs")
)
