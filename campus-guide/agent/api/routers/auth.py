# -*- coding: utf-8 -*-
"""管理端认证：登录与登出。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request

import config
from agent.api.models import LoginRequest, LoginResponse, LogoutResponse
from agent.api.security import (
    check_rate_limit,
    issue_token,
    record_fail,
    require_admin,
    reset_fail,
    revoke_token,
    safe_compare,
    verify_password,
)

router = APIRouter(tags=["管理认证"])


@router.post(
    "/api/admin/login",
    response_model=LoginResponse,
    summary="管理员登录",
)
def admin_login(req: LoginRequest, request: Request) -> LoginResponse:
    """用管理端口令换取访问令牌。"""
    ip = request.client.host if request.client else "unknown"
    check_rate_limit(ip)

    password_hash = config.admin_password_hash()
    password_plain = config.admin_password()

    if not password_hash and not password_plain:
        raise HTTPException(status_code=503, detail="未配置管理员口令")

    # 优先校验哈希，回退到明文比对
    valid = False
    if password_hash:
        valid = verify_password(req.password, password_hash)
    elif password_plain:
        valid = safe_compare(req.password, password_plain)

    if not valid:
        record_fail(ip)
        raise HTTPException(status_code=401, detail="管理员口令错误")

    reset_fail(ip)
    token, ttl = issue_token()
    return LoginResponse(token=token, expires_in=ttl)


@router.post(
    "/api/admin/logout",
    response_model=LogoutResponse,
    summary="管理员登出",
    dependencies=[Depends(require_admin)],
)
def admin_logout(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> LogoutResponse:
    """撤销当前管理员令牌。"""
    revoke_token(x_admin_token)
    return LogoutResponse()
