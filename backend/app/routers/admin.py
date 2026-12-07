# -*- coding: utf-8 -*-
"""
模块名称: admin.py
模块功能: 管理员路由——系统概览统计、储户管理（开户/冻结/解冻/重置密码/调账）、
          定期存款方案维护、理财产品维护、密文凭证文件安全审计。
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.algorithms.crypto_vault import credential_vault
from app.algorithms.sorting import quick_sort
from app.core.database import get_db_cursor
from app.core.security import hash_password, require_admin
from app.schemas.models import (
    AdminAdjustBalanceRequest,
    AdminCreateCustomerRequest,
    AdminFixedPlanRequest,
    AdminResetPasswordRequest,
    AdminWealthProductRequest,
)
from app.services import seed_service
from app.services.ledger import (
    RISK_LEVEL_LABELS,
    TX_TYPE_LABELS,
    credit_balance,
    debit_balance,
    fetch_balance,
    normalize_row,
    now_str,
    record_transaction,
    round_money,
)

# 管理员路由实例，统一前缀 /api/admin，所有接口均需管理员权限
router: APIRouter = APIRouter(prefix="/api/admin", tags=["管理员"], dependencies=[Depends(require_admin)])


# ======================================================================
# 一、系统概览
# ======================================================================
@router.get("/overview", summary="系统运营概览统计")
def get_overview() -> Dict[str, Any]:
    """
    统计储户数量、冻结数量、存款总额、定期与理财规模、今日交易笔数等运营指标。

    Args:
        无

    Returns:
        Dict[str, Any]: 统计指标字典（含风险等级分布与最近交易）。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(balance),0) AS total, "
            "COALESCE(SUM(CASE WHEN is_frozen = 1 THEN 1 ELSE 0 END),0) AS frozen "
            "FROM users WHERE role = 'customer'"
        )
        user_stat: Dict[str, Any] = cursor.fetchone() or {}
        cursor.execute("SELECT COALESCE(SUM(principal),0) AS total FROM fixed_deposits WHERE status = 'ACTIVE'")
        fixed_total: float = round_money((cursor.fetchone() or {"total": 0})["total"])
        # 按风险等级统计理财持仓规模
        cursor.execute(
            "SELECT p.risk_level, COALESCE(SUM(h.amount),0) AS total FROM wealth_holdings h "
            "JOIN wealth_products p ON h.product_id = p.id GROUP BY p.risk_level"
        )
        risk_rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
        today_start: str = now_str()[:10] + " 00:00:00"
        cursor.execute("SELECT COUNT(*) AS cnt FROM transactions WHERE created_at >= %s", (today_start,))
        today_tx: int = int((cursor.fetchone() or {"cnt": 0})["cnt"])
        # 最近 10 条全行交易
        cursor.execute(
            "SELECT t.*, u.username, u.card_number FROM transactions t JOIN users u ON t.user_id = u.id "
            "ORDER BY t.created_at DESC, t.id DESC LIMIT 10"
        )
        recent: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    for item in recent:
        item["tx_type_label"] = TX_TYPE_LABELS.get(item["tx_type"], item["tx_type"])
    wealth_by_risk: List[Dict[str, Any]] = [
        {"risk_level": r["risk_level"], "risk_label": RISK_LEVEL_LABELS.get(r["risk_level"], ""),
         "total": round_money(r["total"])}
        for r in risk_rows
    ]
    return {
        "customer_count": int(user_stat.get("cnt", 0)),
        "frozen_count": int(user_stat.get("frozen", 0) or 0),
        "demand_total": round_money(user_stat.get("total", 0)),
        "fixed_total": fixed_total,
        "wealth_total": round_money(sum(r["total"] for r in wealth_by_risk)),
        "wealth_by_risk": wealth_by_risk,
        "today_transactions": today_tx,
        "recent_transactions": recent,
        "hash_index_size": len(seed_service.card_hash_index),
    }


# ======================================================================
# 二、储户管理
# ======================================================================
@router.get("/customers", summary="分页查询储户列表")
def list_customers(
    keyword: str = Query(default="", description="按卡号/姓名模糊搜索"),
    status_filter: str = Query(default="all", alias="status", description="all / frozen / normal"),
    sort_by: str = Query(default="card", description="card / balance / name"),
    order: str = Query(default="asc", description="asc / desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
) -> Dict[str, Any]:
    """
    查询储户列表，支持关键字搜索、状态筛选、快速排序与分页。

    Args:
        keyword: 搜索关键字。
        status_filter: 账户状态筛选。
        sort_by: 排序字段。
        order: 排序方向。
        page: 页码（从 1 开始）。
        page_size: 每页条数。

    Returns:
        Dict[str, Any]: 分页结果（total、items）。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, card_number, username, balance, failed_attempts, is_frozen, phone, created_at "
            "FROM users WHERE role = 'customer'"
        )
        rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    # 内存过滤：关键字与冻结状态
    kw: str = keyword.strip()
    if kw:
        rows = [r for r in rows if kw in r["card_number"] or kw in r["username"]]
    if status_filter == "frozen":
        rows = [r for r in rows if r["is_frozen"]]
    elif status_filter == "normal":
        rows = [r for r in rows if not r["is_frozen"]]

    # 使用自研快速排序
    descending: bool = order.lower() == "desc"
    key_map = {
        "balance": lambda r: r["balance"],
        "name": lambda r: r["username"],
    }
    rows = quick_sort(rows, key_func=key_map.get(sort_by, lambda r: r["card_number"]), reverse=descending)

    # 分页切片
    start_index: int = (page - 1) * page_size
    return {"total": len(rows), "page": page, "page_size": page_size,
            "items": rows[start_index:start_index + page_size]}


@router.post("/customers", summary="新增储户（开户）")
def create_customer(payload: AdminCreateCustomerRequest) -> Dict[str, Any]:
    """
    管理员为新储户开户，同步写入数据库、密文凭证文件与哈希索引。

    Args:
        payload: 开户请求体。

    Returns:
        Dict[str, Any]: 开户结果。
    """
    card_number: str = payload.card_number.strip()
    if seed_service.card_hash_index.get(card_number) is not None:
        raise HTTPException(status_code=400, detail="该卡号已存在。")

    with get_db_cursor() as cursor:
        cursor.execute(
            "INSERT INTO users (card_number, username, password_hash, role, balance, phone, created_at, updated_at) "
            "VALUES (%s, %s, %s, 'customer', %s, %s, %s, %s)",
            (card_number, payload.username, hash_password(payload.password),
             round_money(payload.initial_balance), payload.phone, now_str(), now_str()),
        )
        user_id: int = cursor.lastrowid
        if payload.initial_balance > 0:
            record_transaction(cursor, user_id, "DEPOSIT", payload.initial_balance,
                               payload.initial_balance, "BANK-OPEN", "开户初始活期存款")

    # 同步密文文件与内存哈希索引
    credential_vault.upsert_credential(card_number, payload.password, "customer", payload.username)
    seed_service.refresh_card_hash_index()
    return {"message": f"储户 {payload.username}（{card_number}）开户成功。", "id": user_id}


@router.post("/customers/{user_id}/freeze", summary="冻结储户账号")
def freeze_customer(user_id: int) -> Dict[str, str]:
    """
    管理员手动冻结储户账号。

    Args:
        user_id: 储户 ID。

    Returns:
        Dict[str, str]: 操作结果。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "UPDATE users SET is_frozen = 1, updated_at = %s WHERE id = %s AND role = 'customer'",
            (now_str(), user_id),
        )
        if cursor.rowcount != 1:
            raise HTTPException(status_code=404, detail="储户不存在。")
    seed_service.refresh_card_hash_index()
    return {"message": "账号已冻结。"}


@router.post("/customers/{user_id}/unfreeze", summary="解冻储户账号")
def unfreeze_customer(user_id: int) -> Dict[str, str]:
    """
    管理员解冻储户账号，并清零连续密码错误次数。

    Args:
        user_id: 储户 ID。

    Returns:
        Dict[str, str]: 操作结果。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "UPDATE users SET is_frozen = 0, failed_attempts = 0, updated_at = %s WHERE id = %s AND role = 'customer'",
            (now_str(), user_id),
        )
        if cursor.rowcount != 1:
            raise HTTPException(status_code=404, detail="储户不存在。")
    seed_service.refresh_card_hash_index()
    return {"message": "账号已解冻，密码错误次数已清零。"}


@router.post("/customers/{user_id}/reset-password", summary="重置储户密码")
def reset_customer_password(user_id: int, payload: AdminResetPasswordRequest) -> Dict[str, str]:
    """
    管理员重置储户登录密码（同步更新密文凭证文件）。

    Args:
        user_id: 储户 ID。
        payload: 新密码请求体。

    Returns:
        Dict[str, str]: 操作结果。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT card_number, username FROM users WHERE id = %s AND role = 'customer'", (user_id,))
        user: Optional[Dict[str, Any]] = cursor.fetchone()
        if user is None:
            raise HTTPException(status_code=404, detail="储户不存在。")
        cursor.execute(
            "UPDATE users SET password_hash = %s, failed_attempts = 0, updated_at = %s WHERE id = %s",
            (hash_password(payload.new_password), now_str(), user_id),
        )
    credential_vault.upsert_credential(user["card_number"], payload.new_password, "customer", user["username"])
    return {"message": f"已将 {user['username']} 的密码重置为新密码。"}


@router.post("/customers/{user_id}/adjust", summary="柜台存取款（调账）")
def adjust_customer_balance(user_id: int, payload: AdminAdjustBalanceRequest) -> Dict[str, Any]:
    """
    管理员为储户办理柜台现金存入（正数）或支取（负数）。

    Args:
        user_id: 储户 ID。
        payload: 调账请求体。

    Returns:
        Dict[str, Any]: 操作结果与最新余额。
    """
    amount: float = round_money(payload.amount)
    if amount == 0:
        raise HTTPException(status_code=400, detail="调账金额不能为 0。")
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM users WHERE id = %s AND role = 'customer'", (user_id,))
        if cursor.fetchone() is None:
            raise HTTPException(status_code=404, detail="储户不存在。")
        if amount > 0:
            credit_balance(cursor, user_id, amount)
            tx_type: str = "DEPOSIT"
        else:
            if not debit_balance(cursor, user_id, -amount):
                raise HTTPException(status_code=400, detail="储户余额不足，无法支取。")
            tx_type = "WITHDRAW"
        new_balance: float = fetch_balance(cursor, user_id)
        record_transaction(cursor, user_id, tx_type, amount, new_balance, "BANK-COUNTER", payload.remark)
    return {"message": "调账成功。", "balance": new_balance}


# ======================================================================
# 三、定期方案维护
# ======================================================================
@router.get("/fixed-plans", summary="查询全部定期方案")
def admin_list_fixed_plans() -> List[Dict[str, Any]]:
    """
    查询全部定期存款方案（含已下架）。

    Args:
        无

    Returns:
        List[Dict[str, Any]]: 方案列表（按存期升序）。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM fixed_deposit_plans")
        plans: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
    return quick_sort(plans, key_func=lambda p: p["term_months"])


@router.post("/fixed-plans", summary="新增定期方案")
def admin_create_fixed_plan(payload: AdminFixedPlanRequest) -> Dict[str, Any]:
    """
    新增定期存款方案。

    Args:
        payload: 方案请求体。

    Returns:
        Dict[str, Any]: 新增结果。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM fixed_deposit_plans WHERE term_months = %s", (payload.term_months,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="该存期的定期方案已存在。")
        cursor.execute(
            "INSERT INTO fixed_deposit_plans (name, term_months, annual_rate, min_amount, description, is_active, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (payload.name, payload.term_months, payload.annual_rate, payload.min_amount,
             payload.description, 1 if payload.is_active else 0, now_str()),
        )
        new_id: int = cursor.lastrowid
    return {"message": "定期方案已新增。", "id": new_id}


@router.put("/fixed-plans/{plan_id}", summary="修改定期方案")
def admin_update_fixed_plan(plan_id: int, payload: AdminFixedPlanRequest) -> Dict[str, str]:
    """
    修改定期存款方案（利率调整、上下架等），已存入的存单利率不受影响。

    Args:
        plan_id: 方案 ID。
        payload: 方案请求体。

    Returns:
        Dict[str, str]: 修改结果。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "UPDATE fixed_deposit_plans SET name=%s, term_months=%s, annual_rate=%s, min_amount=%s, "
            "description=%s, is_active=%s WHERE id=%s",
            (payload.name, payload.term_months, payload.annual_rate, payload.min_amount,
             payload.description, 1 if payload.is_active else 0, plan_id),
        )
    return {"message": "定期方案已更新。"}


# ======================================================================
# 四、理财产品维护
# ======================================================================
@router.get("/wealth-products", summary="查询全部理财产品")
def admin_list_products() -> List[Dict[str, Any]]:
    """
    查询全部理财产品（含停售）。

    Args:
        无

    Returns:
        List[Dict[str, Any]]: 产品列表。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM wealth_products")
        products: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
    for prod in products:
        prod["risk_label"] = RISK_LEVEL_LABELS.get(prod["risk_level"], prod["risk_level"])
    return quick_sort(products, key_func=lambda p: p["code"])


def _validate_risk_level(risk_level: str) -> None:
    """
    校验风险等级编码是否合法。

    Args:
        risk_level: 风险等级编码。

    Returns:
        None
    """
    if risk_level not in RISK_LEVEL_LABELS:
        raise HTTPException(status_code=400, detail="风险等级必须为 PRINCIPAL_PROTECTED/LOW/MEDIUM/HIGH 之一。")


@router.post("/wealth-products", summary="新增理财产品")
def admin_create_product(payload: AdminWealthProductRequest) -> Dict[str, Any]:
    """
    新增理财产品。

    Args:
        payload: 产品请求体。

    Returns:
        Dict[str, Any]: 新增结果。
    """
    _validate_risk_level(payload.risk_level)
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM wealth_products WHERE code = %s", (payload.code,))
        if cursor.fetchone():
            raise HTTPException(status_code=400, detail="产品编码已存在。")
        cursor.execute(
            "INSERT INTO wealth_products (code, name, risk_level, expected_return_rate, min_purchase, lock_days, "
            "description, is_active, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (payload.code, payload.name, payload.risk_level, payload.expected_return_rate, payload.min_purchase,
             payload.lock_days, payload.description, 1 if payload.is_active else 0, now_str()),
        )
        new_id: int = cursor.lastrowid
    return {"message": "理财产品已上架。", "id": new_id}


@router.put("/wealth-products/{product_id}", summary="修改理财产品")
def admin_update_product(product_id: int, payload: AdminWealthProductRequest) -> Dict[str, str]:
    """
    修改理财产品信息（收益率、起购金额、在售状态等）。

    Args:
        product_id: 产品 ID。
        payload: 产品请求体。

    Returns:
        Dict[str, str]: 修改结果。
    """
    _validate_risk_level(payload.risk_level)
    with get_db_cursor() as cursor:
        cursor.execute(
            "UPDATE wealth_products SET code=%s, name=%s, risk_level=%s, expected_return_rate=%s, min_purchase=%s, "
            "lock_days=%s, description=%s, is_active=%s WHERE id=%s",
            (payload.code, payload.name, payload.risk_level, payload.expected_return_rate, payload.min_purchase,
             payload.lock_days, payload.description, 1 if payload.is_active else 0, product_id),
        )
    return {"message": "理财产品已更新。"}


# ======================================================================
# 五、安全审计
# ======================================================================
@router.get("/vault", summary="【选做2】密文凭证文件审计")
def get_vault_audit() -> Dict[str, Any]:
    """
    查看密文凭证文件的元数据与密文预览，证明卡号密码以密文形式存储。

    Args:
        无

    Returns:
        Dict[str, Any]: 审计信息。
    """
    return credential_vault.get_vault_audit_info()
