# -*- coding: utf-8 -*-
"""
模块名称: auth.py
模块功能: 认证路由——登录（密码验证 + 连续 3 次错误冻结）、安全退出、
          获取当前用户信息、修改自身登录密码。
          登录校验流程严格包含【选做2】的“读取密文文件 -> 解密 -> 比对”过程。
"""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.algorithms.crypto_vault import credential_vault
from app.core.config import settings
from app.core.database import get_db_cursor
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    revoke_token,
    verify_password,
)
from app.schemas.models import ChangePasswordRequest, LoginRequest, RegisterRequest
from app.services import seed_service
from app.services.ledger import (
    fetch_balance,
    normalize_row,
    now_str,
    record_transaction,
    round_money,
)

# 认证模块路由实例，统一前缀 /api/auth
router: APIRouter = APIRouter(prefix="/api/auth", tags=["认证与安全"])


@router.post("/login", summary="卡号密码登录（连续错误3次冻结）")
def login(payload: LoginRequest) -> Dict[str, Any]:
    """
    用户登录接口。

    处理流程：
      1. 通过自研链地址法哈希表 O(1) 定位卡号是否存在；
      2. 检查账号是否已冻结；
      3. 读取密文凭证文件并解密，比对卡号与密码（选做2）；同时校验数据库 bcrypt 哈希；
      4. 密码错误则累加失败次数，达到 3 次立即冻结账号；
      5. 密码正确则清零失败次数并签发 JWT 令牌。

    Args:
        payload: 登录请求体，包含卡号与密码。

    Returns:
        Dict[str, Any]: 包含 access_token、角色与用户基本信息的字典。
    """
    # 去除卡号首尾空白字符
    card_number: str = payload.card_number.strip()

    # 第 1 步：哈希索引快速判断卡号是否存在
    index_entry: Optional[Dict[str, Any]] = seed_service.card_hash_index.get(card_number)
    if index_entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="卡号不存在，请检查后重新输入。",
        )

    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, card_number, username, password_hash, role,
                   balance, failed_attempts, is_frozen
            FROM users WHERE card_number = %s
            """,
            (card_number,),
        )
        user: Optional[Dict[str, Any]] = cursor.fetchone()

        if user is None:
            raise HTTPException(status_code=404, detail="卡号不存在，请检查后重新输入。")

        # 第 2 步：冻结账号直接拒绝登录
        if bool(user["is_frozen"]):
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="该账号已被冻结（连续输错密码 3 次），请联系银行管理员解冻。",
            )

        # 第 3 步：从密文文件解密并比对凭证，同时校验数据库哈希（双重校验）
        vault_card_exists, vault_pw_match = credential_vault.verify_credential_from_file(
            card_number, payload.password
        )
        db_pw_match: bool = verify_password(payload.password, user["password_hash"])
        password_ok: bool = vault_card_exists and vault_pw_match and db_pw_match

        if not password_ok:
            # 第 4 步：累加连续失败次数，达到阈值即冻结
            new_failures: int = int(user["failed_attempts"]) + 1
            should_freeze: bool = new_failures >= settings.MAX_LOGIN_FAILURES
            cursor.execute(
                "UPDATE users SET failed_attempts = %s, is_frozen = %s, updated_at = %s WHERE id = %s",
                (new_failures, 1 if should_freeze else 0, now_str(), user["id"]),
            )
            remaining: int = max(0, settings.MAX_LOGIN_FAILURES - new_failures)
            # 失败计数需要持久化，因此在抛异常前主动构造提示信息（由上下文管理器提交）
            error_detail: str = (
                f"密码错误已达 {settings.MAX_LOGIN_FAILURES} 次，账号已被冻结！请联系管理员解冻。"
                if should_freeze
                else f"密码错误，您还有 {remaining} 次尝试机会。"
            )
            error_code: int = status.HTTP_423_LOCKED if should_freeze else status.HTTP_401_UNAUTHORIZED
        else:
            # 第 5 步：登录成功，清零失败次数
            cursor.execute(
                "UPDATE users SET failed_attempts = 0, updated_at = %s WHERE id = %s",
                (now_str(), user["id"]),
            )
            error_detail = ""
            error_code = 0

    # 事务已提交后再抛出错误，确保失败次数与冻结状态已写入数据库
    if error_code:
        raise HTTPException(status_code=error_code, detail=error_detail)

    # 签发 JWT 访问令牌
    token: str = create_access_token(int(user["id"]), user["card_number"], user["role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "role": user["role"],
        "user": {
            "id": user["id"],
            "card_number": user["card_number"],
            "username": user["username"],
            "role": user["role"],
        },
    }


@router.post("/logout", summary="安全退出终端系统")
def logout(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, str]:
    """
    安全退出接口：将当前 JWT 令牌加入黑名单使其立即失效。

    Args:
        current_user: 当前登录用户（依赖注入）。

    Returns:
        Dict[str, str]: 退出成功提示信息。
    """
    revoke_token(current_user["token"])
    return {"message": f"{current_user['username']}，您已安全退出网上银行系统，欢迎再次使用！"}


@router.get("/me", summary="获取当前登录用户信息")
def get_me(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """
    获取当前登录用户的基本信息。

    Args:
        current_user: 当前登录用户（依赖注入）。

    Returns:
        Dict[str, Any]: 用户基本信息字典（不含令牌与密码）。
    """
    user_info: Dict[str, Any] = normalize_row(current_user)
    user_info.pop("token", None)
    return user_info


@router.post("/change-password", summary="修改登录密码")
def change_password(
    payload: ChangePasswordRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, str]:
    """
    用户修改自己的登录密码，并同步更新数据库哈希与密文凭证文件。

    Args:
        payload: 修改密码请求体（原密码、新密码）。
        current_user: 当前登录用户（依赖注入）。

    Returns:
        Dict[str, str]: 修改成功提示信息。
    """
    if payload.old_password == payload.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与原密码相同。")

    with get_db_cursor() as cursor:
        cursor.execute("SELECT password_hash FROM users WHERE id = %s", (current_user["id"],))
        row: Optional[Dict[str, Any]] = cursor.fetchone()
        # 校验原密码是否正确
        if row is None or not verify_password(payload.old_password, row["password_hash"]):
            raise HTTPException(status_code=400, detail="原密码输入错误。")

        # 更新数据库中的 bcrypt 哈希
        cursor.execute(
            "UPDATE users SET password_hash = %s, updated_at = %s WHERE id = %s",
            (hash_password(payload.new_password), now_str(), current_user["id"]),
        )
        # 记录一条操作历史（金额为 0）
        record_transaction(
            cursor,
            current_user["id"],
            "PASSWORD_CHANGE",
            0.0,
            fetch_balance(cursor, current_user["id"]),
            "",
            "用户修改登录密码",
        )

    # 同步把新密码加密写入密文凭证文件
    credential_vault.upsert_credential(
        current_user["card_number"],
        payload.new_password,
        current_user["role"],
        current_user["username"],
    )
    return {"message": "密码修改成功，请牢记新密码。"}


@router.get("/check-card", summary="检测卡号是否已注册")
def check_card_registered(
    card_number: str = Query(..., min_length=4, max_length=32, description="待检测的银行卡号"),
) -> Dict[str, Any]:
    """
    实时检测指定卡号是否已被注册。

    结合内存链地址法哈希索引 O(1) 检索与数据库兜底查询，
    为网页端自助开户注册提供即时反馈。

    Args:
        card_number: 待检测的银行卡号字符串。

    Returns:
        Dict[str, Any]: 包含 registered（是否已注册）与 message 提示信息的字典。
    """
    clean_card: str = card_number.strip()
    # 先查内存哈希索引，再查数据库确保与外部变更保持一致
    exists_in_index: bool = seed_service.card_hash_index.get(clean_card) is not None
    exists_in_db: bool = False
    if not exists_in_index:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT id FROM users WHERE card_number = %s", (clean_card,))
            exists_in_db = cursor.fetchone() is not None

    is_registered: bool = exists_in_index or exists_in_db
    return {
        "card_number": clean_card,
        "registered": is_registered,
        "message": "该卡号已注册，请直接登录或更换新卡号。" if is_registered else "该卡号未注册，可以开户使用。",
    }


@router.post("/register", summary="储户自助开户注册（验证两次密码）")
def register_customer(payload: RegisterRequest) -> Dict[str, Any]:
    """
    网页端自助开户注册接口。

    校验流程：
      1. 校验两次输入的密码是否完全一致；
      2. 检测卡号是否已注册（哈希索引 + 数据库双重检测）；
      3. 在数据库事务中创建储户记录（bcrypt 哈希）及开户初始存款流水；
      4. 同步加密写入【选做2】密文凭证文件 credentials.enc；
      5. 刷新内存卡号链地址法哈希索引表，注册后立即可登录。

    Args:
        payload: 注册请求体（卡号、姓名、手机号、密码、确认密码、初始存款）。

    Returns:
        Dict[str, Any]: 注册成功提示、新用户 ID 与卡号。
    """
    clean_card: str = payload.card_number.strip()
    clean_name: str = payload.username.strip()

    # 1. 校验两次密码是否一致
    if payload.password != payload.confirm_password:
        raise HTTPException(status_code=400, detail="两次输入的密码不一致，请重新核对。")

    # 2. 校验卡号是否已被占用
    if seed_service.card_hash_index.get(clean_card) is not None:
        raise HTTPException(status_code=409, detail="该卡号已注册，请直接登录或更换新卡号。")

    init_balance: float = round_money(payload.initial_balance)
    now_text: str = now_str()

    # 3. 写入 MySQL / SQLite 用户表与开户流水
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM users WHERE card_number = %s", (clean_card,))
        if cursor.fetchone() is not None:
            raise HTTPException(status_code=409, detail="该卡号已注册，请直接登录或更换新卡号。")

        cursor.execute(
            """
            INSERT INTO users (card_number, username, password_hash, role, balance, phone, created_at, updated_at)
            VALUES (%s, %s, %s, 'customer', %s, %s, %s, %s)
            """,
            (clean_card, clean_name, hash_password(payload.password), init_balance, payload.phone.strip(), now_text, now_text),
        )
        new_user_id: int = cursor.lastrowid
        if init_balance > 0:
            record_transaction(
                cursor,
                new_user_id,
                "DEPOSIT",
                init_balance,
                init_balance,
                "BANK-OPEN",
                "网页自助开户初始存款",
            )

    # 4. 同步写入密文凭证文件，保证登录解密校验通过
    credential_vault.upsert_credential(clean_card, payload.password, "customer", clean_name)

    # 5. 刷新内存哈希索引
    seed_service.refresh_card_hash_index()

    return {
        "message": f"开户注册成功！欢迎 {clean_name}，卡号 {clean_card} 已可直接登录。",
        "id": new_user_id,
        "card_number": clean_card,
    }
