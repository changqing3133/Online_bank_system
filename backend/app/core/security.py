# -*- coding: utf-8 -*-
"""
模块名称: security.py
模块功能: 实现系统认证与安全防护组件，包括 bcrypt 密码加盐哈希校验、
          JWT 访问令牌签发与解析、令牌黑名单（安全退出）以及角色权限校验依赖。
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Set

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.database import get_db_cursor

# HTTP Bearer 认证方案提取器，用于从请求头 Authorization 中解析 JWT
bearer_scheme: HTTPBearer = HTTPBearer(auto_error=False)

# 已主动退出登录的 JWT 令牌黑名单集合（实现安全退出终端系统）
revoked_tokens: Set[str] = set()


def hash_password(plain_password: str) -> str:
    """
    使用 bcrypt 算法对明文密码进行加盐哈希。

    Args:
        plain_password: 用户输入的明文密码字符串。

    Returns:
        str: UTF-8 编码的 bcrypt 哈希字符串（包含盐值与轮数）。
    """
    # 将明文密码编码为字节串并生成随机盐值
    password_bytes: bytes = plain_password.encode("utf-8")
    salt: bytes = bcrypt.gensalt(rounds=10)
    # 计算加盐哈希结果并解码为字符串保存
    hashed_bytes: bytes = bcrypt.hashpw(password_bytes, salt)
    return hashed_bytes.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """
    校验明文密码是否与存储的 bcrypt 哈希值匹配。

    Args:
        plain_password: 用户输入的待校验明文密码。
        password_hash: 数据库中保存的 bcrypt 哈希字符串。

    Returns:
        bool: 匹配返回 True，不匹配返回 False。
    """
    try:
        # 使用常量时间比对验证密码，防止计时攻击
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(user_id: int, card_number: str, role: str) -> str:
    """
    为登录成功的用户签发 JWT 访问令牌。

    Args:
        user_id: 用户数据库主键 ID。
        card_number: 用户银行卡号或管理员账号。
        role: 用户角色（"admin" 或 "customer"）。

    Returns:
        str: 编码签名后的 JWT 字符串。
    """
    # 计算令牌过期时间点（UTC 时间）
    expire_time: datetime = datetime.now(timezone.utc) + timedelta(
        minutes=settings.JWT_EXPIRE_MINUTES
    )
    # 组装 JWT 载荷字段
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "card_number": card_number,
        "role": role,
        "exp": expire_time,
    }
    # 使用 HS256 算法签发令牌
    token: str = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    return token


def revoke_token(token: str) -> None:
    """
    将指定 JWT 令牌加入黑名单，使其立即失效（用于安全退出系统）。

    Args:
        token: 需要注销的 JWT 字符串。

    Returns:
        None
    """
    revoked_tokens.add(token)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> Dict[str, Any]:
    """
    FastAPI 依赖项：解析并验证当前请求的登录用户身份。

    Args:
        credentials: 从 HTTP Authorization 头提取的 Bearer 凭证对象。

    Returns:
        Dict[str, Any]: 当前已认证用户的完整数据库记录字典（附带原始 token）。
    """
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未提供有效的登录凭证，请先登录系统。",
        )

    # 提取原始 JWT 字符串并检查是否已退出注销
    token: str = credentials.credentials
    if token in revoked_tokens:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="当前会话已安全退出，请重新登录。",
        )

    try:
        # 校验签名与过期时间并解码载荷
        payload: Dict[str, Any] = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        user_id: int = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录凭证无效或已过期，请重新登录。",
        )

    # 从数据库查询最新用户状态，确保冻结状态实时生效
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, card_number, username, role, balance,
                   failed_attempts, is_frozen, phone, created_at
            FROM users
            WHERE id = %s
            """,
            (user_id,),
        )
        user: Dict[str, Any] | None = cursor.fetchone()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账户不存在或已被移除。",
        )

    if bool(user["is_frozen"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="该账号已被冻结，请联系银行管理员解冻。",
        )

    # 附加令牌字段，便于退出接口将其注销
    user["token"] = token
    return user


def require_admin(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """
    FastAPI 依赖项：校验当前用户是否具备管理员角色权限。

    Args:
        current_user: 通过 get_current_user 解析出的当前登录用户字典。

    Returns:
        Dict[str, Any]: 通过权限校验的管理员用户字典。
    """
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足：该操作仅限银行管理员执行。",
        )
    return current_user
