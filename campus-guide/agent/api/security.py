# -*- coding: utf-8 -*-
"""管理端安全：口令校验、令牌签发与接口依赖。

令牌保存于进程内存，服务重启后失效；单进程部署有效，多进程部署需替换为共享存储。
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time

from fastapi import Header, HTTPException

import config
from agent.api.common import log_event

_TOKEN_LOCK = threading.Lock()
_TOKENS: dict[str, float] = {}


def token_ttl() -> int:
    """令牌有效期（秒），最小 60 秒。"""
    return max(60, config.admin_token_ttl_seconds())


def issue_token() -> tuple[str, int]:
    """签发一个管理员令牌，返回 (token, ttl)；顺带清理过期令牌。"""
    ttl = token_ttl()
    token = secrets.token_urlsafe(32)
    now = time.time()
    with _TOKEN_LOCK:
        for key, expiry in list(_TOKENS.items()):
            if expiry < now:
                _TOKENS.pop(key, None)
        _TOKENS[token] = now + ttl
    return token, ttl


def revoke_token(token: str | None) -> None:
    """撤销指定令牌。"""
    with _TOKEN_LOCK:
        _TOKENS.pop(token or "", None)


def require_admin(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    """校验管理员令牌。

    Args:
        x_admin_token: 请求头 X-Admin-Token。

    Raises:
        HTTPException: 503 未配置管理员口令；401 缺少或无效令牌。
    """
    if not config.admin_password_hash() and not config.admin_password():
        raise HTTPException(status_code=503, detail="未配置管理员口令")
    if not x_admin_token:
        raise HTTPException(status_code=401, detail="缺少 X-Admin-Token")
    now = time.time()
    with _TOKEN_LOCK:
        expiry = _TOKENS.get(x_admin_token)
        if not expiry or expiry < now:
            _TOKENS.pop(x_admin_token, None)
            raise HTTPException(status_code=401, detail="令牌无效或已过期")


def safe_compare(a: str, b: str) -> bool:
    """常量时间比较；统一编码为 UTF-8 bytes，避免非 ASCII 口令抛 TypeError。"""
    return secrets.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def hash_password(password: str) -> str:
    """scrypt 哈希，返回 'scrypt:<salt_hex>:<hash_hex>'。"""
    salt = os.urandom(16)
    hashed = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt:{salt.hex()}:{hashed.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验口令与哈希。stored 格式 'scrypt:<salt_hex>:<hash_hex>'。"""
    if not stored.startswith("scrypt:"):
        return False
    parts = stored.split(":")
    if len(parts) != 3:
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
        return secrets.compare_digest(actual, expected)
    except Exception:  # noqa: BLE001
        return False


# 失败计数与锁定（进程内，单实例）
_LOGIN_FAILS: dict[str, int] = {}  # IP -> 失败次数
_LOGIN_LOCKED: dict[str, float] = {}  # IP -> 解锁时间戳
_LOGIN_LOCK = threading.Lock()

MAX_LOGIN_FAILS = 10
LOCK_SECONDS = 900


def check_rate_limit(ip: str) -> None:
    """登录失败限速：同 IP 累计 10 次失败锁定 15 分钟。"""
    now = time.time()
    with _LOGIN_LOCK:
        if ip in _LOGIN_LOCKED:
            if now < _LOGIN_LOCKED[ip]:
                remain = int(_LOGIN_LOCKED[ip] - now)
                raise HTTPException(status_code=429, detail=f"失败次数过多，请 {remain} 秒后重试")
            del _LOGIN_LOCKED[ip]
            _LOGIN_FAILS.pop(ip, None)


def record_fail(ip: str) -> None:
    """记录失败，累计 10 次锁定 15 分钟。"""
    with _LOGIN_LOCK:
        _LOGIN_FAILS[ip] = _LOGIN_FAILS.get(ip, 0) + 1
        if _LOGIN_FAILS[ip] >= MAX_LOGIN_FAILS:
            _LOGIN_LOCKED[ip] = time.time() + LOCK_SECONDS
            log_event(logging.WARNING, "login_locked", ip=ip, fails=_LOGIN_FAILS[ip])


def reset_fail(ip: str) -> None:
    """成功登录，清空失败计数。"""
    with _LOGIN_LOCK:
        _LOGIN_FAILS.pop(ip, None)
        _LOGIN_LOCKED.pop(ip, None)
