# -*- coding: utf-8 -*-
"""集中配置：加载 `.env` 并按需读取环境变量。

所有读取函数都在调用时读 `os.environ`，因此测试里的 monkeypatch 可以生效；
`.env` 只在模块导入时加载一次，不覆盖已经存在的环境变量。
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def _get(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _int(key: str, default: int) -> int:
    raw = _get(key)
    return int(raw) if raw.isdigit() else default


def _float(key: str, default: float) -> float:
    raw = _get(key)
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


# ---- 大模型 ----
def deepseek_api_key() -> str:
    return _get("DEEPSEEK_API_KEY")


def deepseek_base_url() -> str:
    return _get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")


def llm_model() -> str:
    return _get("LLM_MODEL", "deepseek-chat")


def llm_temperature() -> float:
    return _float("LLM_TEMPERATURE", 0.2)


def ask_total_timeout() -> float:
    return min(600.0, max(1.0, _float("ASK_TOTAL_TIMEOUT", 60)))


def smart_total_timeout() -> float:
    return min(90.0, max(1.0, _float("SMART_TOTAL_TIMEOUT", 90)))


def planner_timeout() -> float:
    return min(ask_total_timeout(), max(0.1, _float("PLANNER_TIMEOUT", 12)))


def smart_max_tasks() -> int:
    return min(10, max(1, _int("SMART_MAX_TASKS", 5)))


def smart_max_queries() -> int:
    return min(4, max(1, _int("SMART_MAX_QUERIES_PER_TASK", 2)))


def smart_max_evidence() -> int:
    return min(20, max(smart_max_tasks(), _int("SMART_MAX_EVIDENCE", 10)))


def context_turns() -> int:
    return min(6, max(1, _int("CHAT_CONTEXT_TURNS", 3)))


def context_chars() -> int:
    return min(3000, max(100, _int("CHAT_CONTEXT_MAX_CHARS", 1500)))


def llm_max_concurrency() -> int:
    return max(1, _int("LLM_MAX_CONCURRENCY", 4))


def llm_queue_timeout() -> float:
    return min(300.0, max(0.0, _float("LLM_QUEUE_TIMEOUT", 5.0)))


def llm_timeout() -> float:
    return min(600.0, max(0.01, _float("LLM_TIMEOUT", 60.0)))


def llm_connect_timeout() -> float:
    return max(0.1, min(60.0, _float("LLM_CONNECT_TIMEOUT", 8.0)))


def llm_first_content_timeout() -> float:
    return max(0.1, min(60.0, _float("LLM_FIRST_CONTENT_TIMEOUT", 25.0)))


def llm_stream_idle_timeout() -> float:
    return max(0.1, min(60.0, _float("LLM_STREAM_IDLE_TIMEOUT", 15.0)))


def smart_retrieval_workers() -> int:
    return max(1, min(16, _int("SMART_RETRIEVAL_WORKERS", 4)))


def llm_max_retries() -> int:
    return min(5, _int("LLM_MAX_RETRIES", 2))


def llm_retry_backoff() -> float:
    return min(30.0, max(0.01, _float("LLM_RETRY_BACKOFF", 1.0)))


def llm_max_connections() -> int:
    return min(32, max(1, _int("LLM_MAX_CONNECTIONS", 8)))


def llm_max_keepalive_connections() -> int:
    return min(llm_max_connections(), max(0, _int("LLM_MAX_KEEPALIVE_CONNECTIONS", 4)))


def llm_keepalive_expiry() -> float:
    return min(300.0, max(0.0, _float("LLM_KEEPALIVE_EXPIRY", 30.0)))


def sse_heartbeat_interval() -> float:
    return min(30.0, max(0.5, _float("SSE_HEARTBEAT_INTERVAL", 2.0)))


# ---- 嵌入模型 ----
def embedding_provider() -> str:
    """嵌入实现选择：hash（默认，本地字符哈希）或 bge（本地语义模型）。"""
    return _get("EMBEDDING_PROVIDER", "hash").lower()


def embedding_model() -> str:
    """bge 模型名（仅 EMBEDDING_PROVIDER=bge 时读取）。"""
    return _get("EMBEDDING_MODEL", "BAAI/bge-small-zh-v1.5")


# ---- 检索 ----
def recall_n() -> int:
    return max(1, _int("RECALL_N", 20))


def top_k() -> int:
    return max(1, _int("TOP_K", 5))


def rrf_k() -> int:
    return max(1, _int("RRF_K", 60))


def refuse_score() -> float:
    return _float("REFUSE_SCORE", 0.15)


# ---- 接口 ----
def api_host() -> str:
    return _get("API_HOST", "127.0.0.1")


def api_port() -> int:
    return _int("API_PORT", 8000)


def api_base_url() -> str:
    return _get("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def use_system_proxy(base_url: str) -> bool:
    """本地回环服务直接连接，防止桌面代理将校内查询转发到外部。"""
    return urlsplit(base_url).hostname not in {"localhost", "127.0.0.1", "::1"}


# ---- 管理端 ----
def admin_password() -> str:
    """明文口令（遗留兼容），新部署应使用 admin_password_hash。"""
    return _get("ADMIN_PASSWORD")


def admin_password_hash() -> str:
    """口令哈希（scrypt），格式 'scrypt:<salt_hex>:<hash_hex>'。"""
    return _get("ADMIN_PASSWORD_HASH")


def admin_token_ttl_seconds() -> int:
    return max(60, _int("ADMIN_TOKEN_TTL_SECONDS", 28800))


# ---- 路径 ----
def _path(key: str, default: str) -> Path:
    return Path(_get(key, default) or default)


def campus_db_path() -> Path:
    return _path("CAMPUS_DB_PATH", "data/campus.sqlite3")


def project_path(path: Path) -> Path:
    """将配置中的相对路径定位到主项目。"""
    return ROOT / path


def kb_database_path() -> Path:
    path = _path("KB_DATABASE_PATH", "data/knowledge.sqlite3")
    if path.anchor and not path.is_absolute():
        raise ValueError(f"KB_DATABASE_PATH 必须是相对于主项目的路径或完整绝对路径：{path}")
    return project_path(path)


def kb_original_dir() -> Path:
    return project_path(_path("KB_ORIGINAL_DIR", "data/originals"))


def kb_backup_dir() -> Path:
    return project_path(_path("KB_BACKUP_DIR", "data/backups"))


def kb_vector_dir() -> Path:
    return project_path(_path("KB_VECTOR_DIR", "data/knowledge_vectors"))


def kb_max_file_bytes() -> int:
    return max(1, _int("KB_MAX_FILE_MB", 20)) * 1024 * 1024


def kb_chunk_max_chars() -> int:
    return max(100, min(790, _int("KB_CHUNK_MAX_SIZE", 700)))


def kb_chunk_target_chars() -> int:
    return min(kb_chunk_max_chars(), max(50, _int("KB_CHUNK_TARGET_SIZE", 450)))


def kb_chunk_overlap_chars() -> int:
    return min(kb_chunk_target_chars() // 3, _int("KB_CHUNK_OVERLAP", 80))


def eval_path() -> Path:
    return _path("EVAL_PATH", "data/eval/questions.csv")


def eval_summary_path() -> Path:
    return Path(_get("EVAL_SUMMARY_PATH", "eval/results/summary.json"))


def eval_results_dir() -> Path:
    """评测结果根目录；每次运行在其下写入 YYYYMMDD_HHMMSS 时间目录。"""
    return Path(_get("EVAL_RESULTS_DIR", "eval/results"))


# ---- 运行时 ----
def log_level() -> str:
    return _get("LOG_LEVEL", "INFO").upper()


def log_dir() -> Path:
    return _path("LOG_DIR", "logs")


def log_retention_days() -> int:
    return max(1, _int("LOG_RETENTION_DAYS", 14))


def tool_timeout() -> float:
    return _float("TOOL_TIMEOUT", 8.0)
