# -*- coding: utf-8 -*-
"""
模块名称: customer.py
模块功能: 储户业务路由——账户查询、历史记录、余额预测（选做1）、
          定活期互转、理财产品购买/转出、行内转账。
"""

import random
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.algorithms.crypto_vault import credential_vault
from app.algorithms.forecasting import forecast_account_balance
from app.algorithms.sorting import merge_sort, quick_sort
from app.core.config import settings
from app.core.database import get_db_cursor
from app.core.security import get_current_user, verify_password
from app.schemas.models import (
    FixedDepositCreateRequest,
    FixedDepositRedeemRequest,
    TransferRequest,
    WealthBuyRequest,
    WealthRedeemRequest,
)
from app.services import seed_service
from app.services.ledger import (
    RISK_LEVEL_LABELS,
    RISK_LEVEL_ORDER,
    TX_TYPE_LABELS,
    credit_balance,
    debit_balance,
    fetch_balance,
    mask_name,
    normalize_row,
    now_str,
    parse_dt,
    record_transaction,
    round_money,
)

# 储户业务路由实例，统一前缀 /api/customer
router: APIRouter = APIRouter(prefix="/api/customer", tags=["储户业务"])

# 单笔转账金额上限（元）
SINGLE_TRANSFER_LIMIT: float = 200000.00

# 单日累计转账金额上限（元）
DAILY_TRANSFER_LIMIT: float = 500000.00


def _require_customer(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """
    依赖项：校验当前用户为储户角色（管理员无个人账户业务）。

    Args:
        current_user: 当前登录用户。

    Returns:
        Dict[str, Any]: 通过校验的储户用户字典。
    """
    if current_user["role"] != "customer":
        raise HTTPException(status_code=403, detail="该功能仅对储户开放。")
    return current_user


def _verify_trade_password(cursor: Any, user: Dict[str, Any], plain_password: str) -> None:
    """
    资金变动前统一执行交易密码二次验证（密文文件解密比对 + 数据库 bcrypt 双重校验）。

    Args:
        cursor: 当前数据库事务游标。
        user: 当前登录储户信息字典。
        plain_password: 用户输入的交易密码明文。

    Returns:
        None（校验失败时抛出 HTTP 401 异常中止资金操作）。
    """
    cursor.execute("SELECT password_hash FROM users WHERE id = %s", (user["id"],))
    pw_row: Dict[str, Any] = cursor.fetchone() or {}
    _, vault_ok = credential_vault.verify_credential_from_file(user["card_number"], plain_password)
    if not (vault_ok and verify_password(plain_password, pw_row.get("password_hash", ""))):
        raise HTTPException(status_code=401, detail="交易密码错误，操作未执行。")


# ======================================================================
# 一、账户查询
# ======================================================================
@router.get("/account", summary="查询账户信息与资产总览")
def get_account(user: Dict[str, Any] = Depends(_require_customer)) -> Dict[str, Any]:
    """
    查询账户基本信息（用户名、余额）以及定期、理财资产汇总。

    Args:
        user: 当前储户（依赖注入）。

    Returns:
        Dict[str, Any]: 账户信息与资产分布字典。
    """
    with get_db_cursor() as cursor:
        # 汇总持有中的定期本金
        cursor.execute(
            "SELECT COALESCE(SUM(principal), 0) AS total, COUNT(*) AS cnt FROM fixed_deposits "
            "WHERE user_id = %s AND status = 'ACTIVE'",
            (user["id"],),
        )
        fixed_row: Dict[str, Any] = cursor.fetchone() or {"total": 0, "cnt": 0}
        # 查询持有中的理财明细，实时计算浮动收益并计入总资产
        cursor.execute(
            """
            SELECT h.id, h.amount, h.purchased_at, p.risk_level, p.expected_return_rate, p.lock_days
            FROM wealth_holdings h JOIN wealth_products p ON h.product_id = p.id
            WHERE h.user_id = %s AND h.amount > 0
            """,
            (user["id"],),
        )
        wealth_rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
        # 统计历史交易笔数
        cursor.execute("SELECT COUNT(*) AS cnt FROM transactions WHERE user_id = %s", (user["id"],))
        tx_row: Dict[str, Any] = cursor.fetchone() or {"cnt": 0}

    # 按持有天数汇总理财本金与实时估算浮动收益（与“我的持仓”页算法完全一致）
    now_dt: datetime = datetime.now()
    wealth_principal: float = 0.0
    wealth_profit: float = 0.0
    for item in wealth_rows:
        held_days: int = max(0, (now_dt - parse_dt(item["purchased_at"])).days)
        wealth_principal += float(item["amount"])
        wealth_profit += _estimate_wealth_profit(
            float(item["amount"]),
            float(item["expected_return_rate"]),
            held_days,
            item["risk_level"],
            int(item["lock_days"]),
            int(item["id"]) * 1000 + held_days,
        )

    # 各类资产金额（总资产计入理财实时浮动盈亏）
    demand_balance: float = round_money(user["balance"])
    fixed_total: float = round_money(fixed_row["total"])
    wealth_principal = round_money(wealth_principal)
    wealth_profit = round_money(wealth_profit)
    wealth_total: float = round_money(max(0.0, wealth_principal + wealth_profit))
    return {
        "card_number": user["card_number"],
        "username": user["username"],
        "phone": user.get("phone", ""),
        "created_at": normalize_row({"v": user["created_at"]})["v"],
        "balance": demand_balance,
        "fixed_total": fixed_total,
        "fixed_count": int(fixed_row["cnt"]),
        "wealth_principal": wealth_principal,
        "wealth_profit": wealth_profit,
        "wealth_total": wealth_total,
        "wealth_count": len(wealth_rows),
        "total_assets": round_money(demand_balance + fixed_total + wealth_total),
        "transaction_count": int(tx_row["cnt"]),
    }


@router.get("/transactions", summary="查询各类操作历史记录（支持按月份与收支统计）")
def list_transactions(
    tx_type: Optional[str] = Query(default=None, description="按交易类型筛选"),
    month: Optional[str] = Query(default=None, description="按月份筛选，格式 YYYY-MM"),
    direction: Optional[str] = Query(default=None, description="收支方向：income(收入) / expense(支出)"),
    sort_by: str = Query(default="time", description="排序字段：time / amount"),
    order: str = Query(default="desc", description="排序方向：asc / desc"),
    limit: int = Query(default=100, ge=1, le=500, description="返回条数上限"),
    user: Dict[str, Any] = Depends(_require_customer),
) -> Dict[str, Any]:
    """
    查询账户历史操作记录，支持按月份、收支方向与交易类型筛选，
    使用自研稳定归并排序排序，并统计筛选期内的总收入、总支出与净收支。

    Args:
        tx_type: 交易类型筛选条件（可选）。
        month: 月份筛选条件，格式 YYYY-MM（可选）。
        direction: 收支方向筛选，income 表示流入，expense 表示流出（可选）。
        sort_by: 排序字段，time 表示按时间，amount 表示按金额绝对值。
        order: 排序方向。
        limit: 返回记录条数上限。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 包含记录列表、可选月份、收支汇总统计与类型字典的结果。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM transactions WHERE user_id = %s", (user["id"],))
        all_rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    # 提取该账户所有有流水的月份列表（降序，供前端月份下拉选择）
    available_months: List[str] = sorted(
        {str(r["created_at"])[:7] for r in all_rows if r.get("created_at")},
        reverse=True,
    )

    # 依次应用月份、交易类型、收支方向筛选
    filtered_rows: List[Dict[str, Any]] = all_rows
    if month:
        clean_month: str = month.strip()[:7]
        filtered_rows = [r for r in filtered_rows if str(r["created_at"]).startswith(clean_month)]
    if tx_type:
        filtered_rows = [r for r in filtered_rows if r["tx_type"] == tx_type]
    if direction == "income":
        filtered_rows = [r for r in filtered_rows if float(r["amount"]) > 0]
    elif direction == "expense":
        filtered_rows = [r for r in filtered_rows if float(r["amount"]) < 0]

    # 统计当前筛选期内的收入、支出与净收支汇总
    total_income: float = round_money(sum(float(r["amount"]) for r in filtered_rows if float(r["amount"]) > 0))
    total_expense: float = round_money(sum(-float(r["amount"]) for r in filtered_rows if float(r["amount"]) < 0))
    income_count: int = sum(1 for r in filtered_rows if float(r["amount"]) > 0)
    expense_count: int = sum(1 for r in filtered_rows if float(r["amount"]) < 0)

    # 使用归并排序（稳定）：按时间排序时以 (时间, id) 为键，按金额时以绝对值为键
    descending: bool = order.lower() != "asc"
    if sort_by == "amount":
        sorted_rows = merge_sort(filtered_rows, key_func=lambda r: abs(r["amount"]), reverse=descending)
    else:
        sorted_rows = merge_sort(filtered_rows, key_func=lambda r: (r["created_at"], r["id"]), reverse=descending)

    # 附加中文交易类型名称
    for item in sorted_rows:
        item["tx_type_label"] = TX_TYPE_LABELS.get(item["tx_type"], item["tx_type"])

    return {
        "total": len(sorted_rows),
        "items": sorted_rows[:limit],
        "type_labels": TX_TYPE_LABELS,
        "available_months": available_months,
        "summary": {
            "month": month or "全部月份",
            "total_income": total_income,
            "total_expense": total_expense,
            "net_flow": round_money(total_income - total_expense),
            "income_count": income_count,
            "expense_count": expense_count,
        },
    }


@router.get("/forecast", summary="【选做1】历史余额预测分析")
def get_forecast(
    days: int = Query(default=14, ge=3, le=60, description="预测天数"),
    method: str = Query(default="linear", description="预测算法：linear / holt / wma"),
    scope: str = Query(default="total", description="预测口径：total（总资产）/ demand（活期余额）"),
    user: Dict[str, Any] = Depends(_require_customer),
) -> Dict[str, Any]:
    """
    利用账户历史余额数据进行余额预测分析。

    会把当前持有的定期存单与理财持仓一并传入模型：
    买理财 / 存定期被识别为内部划转不计入收支趋势，
    其预期收益与到期回款作为确定性现金流单独叠加。

    Args:
        days: 向未来预测的天数。
        method: 预测算法名称。
        scope: 预测口径。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 预测分析报告（历史序列、预测序列、置信区间、趋势建议）。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id, tx_type, amount, created_at, balance_after FROM transactions WHERE user_id = %s",
            (user["id"],),
        )
        rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
        # 持有中的定期存单
        cursor.execute(
            "SELECT plan_name, principal, annual_rate, term_months, maturity_date FROM fixed_deposits "
            "WHERE user_id = %s AND status = 'ACTIVE'",
            (user["id"],),
        )
        fixed_rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
        # 理财持仓（含实时浮动收益与预期年化收益率）
        cursor.execute(
            "SELECT h.id, p.name, h.amount, h.purchased_at, p.risk_level, p.expected_return_rate, p.lock_days "
            "FROM wealth_holdings h JOIN wealth_products p ON h.product_id = p.id "
            "WHERE h.user_id = %s AND h.amount > 0",
            (user["id"],),
        )
        wealth_rows: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    now_dt: datetime = datetime.now()
    positions: List[Dict[str, Any]] = [
        {"kind": "fixed", "name": f["plan_name"], "principal": f["principal"], "annual_rate": f["annual_rate"],
         "term_months": f["term_months"], "maturity_date": f["maturity_date"], "current_profit": 0.0}
        for f in fixed_rows
    ] + [
        {
            "kind": "wealth",
            "name": w["name"],
            "principal": w["amount"],
            "annual_rate": w["expected_return_rate"],
            "current_profit": _estimate_wealth_profit(
                float(w["amount"]),
                float(w["expected_return_rate"]),
                max(0, (now_dt - parse_dt(w["purchased_at"])).days),
                w["risk_level"],
                int(w["lock_days"]),
                int(w["id"]) * 1000 + max(0, (now_dt - parse_dt(w["purchased_at"])).days),
            ),
        }
        for w in wealth_rows
    ]

    # 先按时间升序排列历史流水，作为时间序列输入
    ordered_rows = merge_sort(rows, key_func=lambda r: (r["created_at"], r["id"]))
    return forecast_account_balance(
        ordered_rows, round_money(user["balance"]), days, method, scope=scope, positions=positions
    )


# ======================================================================
# 二、定活期互转
# ======================================================================
@router.get("/fixed/plans", summary="查询定期存款产品（半年/一年/三年/五年）")
def list_fixed_plans(user: Dict[str, Any] = Depends(_require_customer)) -> List[Dict[str, Any]]:
    """
    查询所有在售的定期存款方案，按存期升序排列。

    Args:
        user: 当前储户。

    Returns:
        List[Dict[str, Any]]: 定期方案列表。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM fixed_deposit_plans WHERE is_active = 1")
        plans: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]
    return quick_sort(plans, key_func=lambda p: p["term_months"])


@router.get("/fixed/deposits", summary="查询我的定期存单")
def list_my_fixed_deposits(user: Dict[str, Any] = Depends(_require_customer)) -> List[Dict[str, Any]]:
    """
    查询当前储户的全部定期存单，并计算每笔存单的到期预期利息与当前可得利息。

    Args:
        user: 当前储户。

    Returns:
        List[Dict[str, Any]]: 定期存单列表（含预期利息字段）。
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT * FROM fixed_deposits WHERE user_id = %s", (user["id"],))
        deposits: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    now_dt: datetime = datetime.now()
    for dep in deposits:
        # 到期应得利息 = 本金 × 年利率 × 存期(年)
        dep["expected_interest"] = round_money(dep["principal"] * dep["annual_rate"] * dep["term_months"] / 12)
        held_days: int = max(0, (now_dt - parse_dt(dep["start_date"])).days)
        dep["held_days"] = held_days
        dep["is_matured"] = now_dt >= parse_dt(dep["maturity_date"])
        # 若此刻提前支取，按活期利率计息
        dep["early_interest"] = round_money(dep["principal"] * settings.DEMAND_ANNUAL_RATE * held_days / 365)
    return merge_sort(deposits, key_func=lambda d: (d["status"] != "ACTIVE", d["start_date"]))


@router.post("/fixed/deposits", summary="活期转定期（购买定期产品）")
def create_fixed_deposit(
    payload: FixedDepositCreateRequest,
    user: Dict[str, Any] = Depends(_require_customer),
) -> Dict[str, Any]:
    """
    将活期余额转入指定期限的定期存款。

    Args:
        payload: 请求体（方案 ID、本金）。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 操作结果（存单信息与最新活期余额）。
    """
    amount: float = round_money(payload.amount)
    with get_db_cursor() as cursor:
        # 涉及资金变动：校验交易密码
        _verify_trade_password(cursor, user, payload.password)
        cursor.execute(
            "SELECT * FROM fixed_deposit_plans WHERE id = %s AND is_active = 1",
            (payload.plan_id,),
        )
        plan: Optional[Dict[str, Any]] = cursor.fetchone()
        if plan is None:
            raise HTTPException(status_code=404, detail="定期方案不存在或已下架。")
        plan = normalize_row(plan)
        if amount < plan["min_amount"]:
            raise HTTPException(status_code=400, detail=f"该定期产品起存金额为 ¥{plan['min_amount']:,.2f}。")

        # 原子扣减活期余额
        if not debit_balance(cursor, user["id"], amount):
            raise HTTPException(status_code=400, detail="活期余额不足，无法转存定期。")

        start_dt: datetime = datetime.now()
        # 到期日按 30.4375 天/月近似计算
        maturity_dt: datetime = start_dt + timedelta(days=round(plan["term_months"] * 30.4375))
        cursor.execute(
            """
            INSERT INTO fixed_deposits
                (user_id, plan_id, plan_name, principal, term_months, annual_rate, status, start_date, maturity_date)
            VALUES (%s, %s, %s, %s, %s, %s, 'ACTIVE', %s, %s)
            """,
            (
                user["id"], plan["id"], plan["name"], amount, plan["term_months"], plan["annual_rate"],
                start_dt.strftime("%Y-%m-%d %H:%M:%S"), maturity_dt.strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        deposit_id: int = cursor.lastrowid
        new_balance: float = fetch_balance(cursor, user["id"])
        record_transaction(cursor, user["id"], "FIXED_IN", -amount, new_balance,
                           f"FD-{deposit_id}", f"活期转定期：{plan['name']}")

    return {
        "message": f"成功转存 {plan['name']} ¥{amount:,.2f}，到期日 {maturity_dt:%Y-%m-%d}。",
        "deposit_id": deposit_id,
        "balance": new_balance,
        "expected_interest": round_money(amount * plan["annual_rate"] * plan["term_months"] / 12),
    }


@router.post("/fixed/deposits/{deposit_id}/redeem", summary="定期转活期（需验证交易密码）")
def redeem_fixed_deposit(
    deposit_id: int,
    payload: FixedDepositRedeemRequest,
    user: Dict[str, Any] = Depends(_require_customer),
) -> Dict[str, Any]:
    """
    将定期存单转回活期：需先校验交易密码；到期按定期利率计息；未到期提前支取按活期利率计息。

    Args:
        deposit_id: 定期存单 ID。
        payload: 请求体（含交易密码）。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 操作结果（本金、利息、最新余额）。
    """
    with get_db_cursor() as cursor:
        # 涉及资金变动：校验交易密码
        _verify_trade_password(cursor, user, payload.password)
        cursor.execute(
            "SELECT * FROM fixed_deposits WHERE id = %s AND user_id = %s",
            (deposit_id, user["id"]),
        )
        deposit: Optional[Dict[str, Any]] = cursor.fetchone()
        if deposit is None:
            raise HTTPException(status_code=404, detail="定期存单不存在。")
        deposit = normalize_row(deposit)
        if deposit["status"] != "ACTIVE":
            raise HTTPException(status_code=400, detail="该存单已转为活期，请勿重复操作。")

        now_dt: datetime = datetime.now()
        is_matured: bool = now_dt >= parse_dt(deposit["maturity_date"])
        held_days: int = max(0, (now_dt - parse_dt(deposit["start_date"])).days)
        # 关键计息逻辑：到期 -> 定期利率；提前支取 -> 活期利率按实际天数
        if is_matured:
            interest: float = round_money(deposit["principal"] * deposit["annual_rate"] * deposit["term_months"] / 12)
            note: str = "到期支取，按定期利率计息"
        else:
            interest = round_money(deposit["principal"] * settings.DEMAND_ANNUAL_RATE * held_days / 365)
            note = "提前支取，按活期利率计息"

        # 条件更新存单状态，防止重复兑付
        cursor.execute(
            "UPDATE fixed_deposits SET status = 'REDEEMED', redeemed_at = %s, interest_earned = %s "
            "WHERE id = %s AND status = 'ACTIVE'",
            (now_str(), interest, deposit_id),
        )
        if cursor.rowcount != 1:
            raise HTTPException(status_code=409, detail="存单状态已变化，请刷新后重试。")

        total_back: float = round_money(deposit["principal"] + interest)
        credit_balance(cursor, user["id"], total_back)
        new_balance: float = fetch_balance(cursor, user["id"])
        record_transaction(cursor, user["id"], "FIXED_OUT", total_back, new_balance,
                           f"FD-{deposit_id}", f"定期转活期（{note}，利息 ¥{interest:.2f}）")

    return {
        "message": f"{note}：本金 ¥{deposit['principal']:,.2f} + 利息 ¥{interest:,.2f} 已转入活期。",
        "principal": deposit["principal"],
        "interest": interest,
        "balance": new_balance,
    }


# ======================================================================
# 三、理财产品
# ======================================================================
@router.get("/wealth/products", summary="查询理财产品（按风险分类）")
def list_wealth_products(
    risk_level: Optional[str] = Query(default=None, description="风险等级筛选"),
    sort_by: str = Query(default="risk", description="排序字段：risk / rate / min"),
    order: str = Query(default="asc", description="排序方向"),
    user: Dict[str, Any] = Depends(_require_customer),
) -> Dict[str, Any]:
    """
    查询在售理财产品，可按风险等级筛选，并使用自研快速排序按收益率/起购金额/风险排序。

    Args:
        risk_level: 风险等级（PRINCIPAL_PROTECTED/LOW/MEDIUM/HIGH）。
        sort_by: 排序字段。
        order: 排序方向。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 产品列表与风险等级字典。
    """
    with get_db_cursor() as cursor:
        if risk_level:
            cursor.execute(
                "SELECT * FROM wealth_products WHERE is_active = 1 AND risk_level = %s", (risk_level,)
            )
        else:
            cursor.execute("SELECT * FROM wealth_products WHERE is_active = 1")
        products: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    # 根据排序字段选择排序键
    descending: bool = order.lower() == "desc"
    if sort_by == "rate":
        products = quick_sort(products, key_func=lambda p: p["expected_return_rate"], reverse=descending)
    elif sort_by == "min":
        products = quick_sort(products, key_func=lambda p: p["min_purchase"], reverse=descending)
    else:
        products = quick_sort(
            products,
            key_func=lambda p: (RISK_LEVEL_ORDER.get(p["risk_level"], 9), p["expected_return_rate"]),
            reverse=descending,
        )
    for prod in products:
        prod["risk_label"] = RISK_LEVEL_LABELS.get(prod["risk_level"], prod["risk_level"])
    return {"items": products, "risk_labels": RISK_LEVEL_LABELS}


def _estimate_wealth_profit(
    principal: float, rate: float, held_days: int, risk_level: str, lock_days: int, seed: int
) -> float:
    """
    估算理财持仓的浮动收益：保本/低风险按预期收益率线性计息；
    中、高风险产品引入确定性伪随机波动因子模拟市场涨跌（高风险可能亏损）。

    Args:
        principal: 持有本金。
        rate: 预期年化收益率。
        held_days: 持有天数。
        risk_level: 风险等级编码。
        lock_days: 建议持有天数（未满则收益打五折，模拟提前赎回费用）。
        seed: 随机种子（保证同一持仓同一天的收益结果可复现）。

    Returns:
        float: 估算收益金额（可能为负数）。
    """
    # 基础收益 = 本金 × 年化收益率 × 持有天数 / 365
    base_profit: float = principal * rate * held_days / 365
    rng: random.Random = random.Random(seed)
    # 按风险等级设置波动区间
    if risk_level == "HIGH":
        factor: float = rng.uniform(-0.8, 1.8)
    elif risk_level == "MEDIUM":
        factor = rng.uniform(0.3, 1.4)
    else:
        factor = 1.0
    profit: float = base_profit * factor
    # 未满建议持有期提前转出，正收益打五折
    if held_days < lock_days and profit > 0:
        profit *= 0.5
    return round_money(profit)


@router.get("/wealth/holdings", summary="查询我的理财持仓")
def list_wealth_holdings(user: Dict[str, Any] = Depends(_require_customer)) -> List[Dict[str, Any]]:
    """
    查询当前储户的理财持仓及实时估算收益。

    Args:
        user: 当前储户。

    Returns:
        List[Dict[str, Any]]: 持仓列表。
    """
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT h.*, p.code, p.name, p.risk_level, p.expected_return_rate, p.lock_days
            FROM wealth_holdings h JOIN wealth_products p ON h.product_id = p.id
            WHERE h.user_id = %s AND h.amount > 0
            """,
            (user["id"],),
        )
        holdings: List[Dict[str, Any]] = [normalize_row(r) for r in cursor.fetchall()]

    now_dt: datetime = datetime.now()
    for item in holdings:
        held_days: int = max(0, (now_dt - parse_dt(item["purchased_at"])).days)
        item["held_days"] = held_days
        item["risk_label"] = RISK_LEVEL_LABELS.get(item["risk_level"], item["risk_level"])
        item["estimated_profit"] = _estimate_wealth_profit(
            item["amount"], item["expected_return_rate"], held_days,
            item["risk_level"], item["lock_days"], item["id"] * 1000 + held_days,
        )
    return holdings


@router.post("/wealth/buy", summary="购买理财产品")
def buy_wealth_product(payload: WealthBuyRequest, user: Dict[str, Any] = Depends(_require_customer)) -> Dict[str, Any]:
    """
    使用活期余额购买理财产品。

    Args:
        payload: 请求体（产品 ID、金额）。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 购买结果与最新余额。
    """
    amount: float = round_money(payload.amount)
    with get_db_cursor() as cursor:
        # 涉及资金变动：校验交易密码
        _verify_trade_password(cursor, user, payload.password)
        cursor.execute("SELECT * FROM wealth_products WHERE id = %s AND is_active = 1", (payload.product_id,))
        product: Optional[Dict[str, Any]] = cursor.fetchone()
        if product is None:
            raise HTTPException(status_code=404, detail="理财产品不存在或已停售。")
        product = normalize_row(product)
        if amount < product["min_purchase"]:
            raise HTTPException(status_code=400, detail=f"该产品起购金额为 ¥{product['min_purchase']:,.2f}。")
        if not debit_balance(cursor, user["id"], amount):
            raise HTTPException(status_code=400, detail="活期余额不足，无法购买。")

        # 已有持仓则追加本金，否则新建持仓
        cursor.execute(
            "SELECT id FROM wealth_holdings WHERE user_id = %s AND product_id = %s",
            (user["id"], product["id"]),
        )
        holding: Optional[Dict[str, Any]] = cursor.fetchone()
        if holding:
            cursor.execute(
                "UPDATE wealth_holdings SET amount = amount + %s, updated_at = %s WHERE id = %s",
                (amount, now_str(), holding["id"]),
            )
        else:
            cursor.execute(
                "INSERT INTO wealth_holdings (user_id, product_id, amount, accumulated_profit, purchased_at, updated_at) "
                "VALUES (%s, %s, %s, 0, %s, %s)",
                (user["id"], product["id"], amount, now_str(), now_str()),
            )
        new_balance: float = fetch_balance(cursor, user["id"])
        record_transaction(cursor, user["id"], "WEALTH_BUY", -amount, new_balance,
                           product["code"], f"购买理财：{product['name']}")

    risk_label: str = RISK_LEVEL_LABELS.get(product["risk_level"], "")
    return {"message": f"成功购买【{risk_label}】{product['name']} ¥{amount:,.2f}。", "balance": new_balance}


@router.post("/wealth/redeem", summary="理财产品转出（赎回至活期）")
def redeem_wealth_product(
    payload: WealthRedeemRequest, user: Dict[str, Any] = Depends(_require_customer)
) -> Dict[str, Any]:
    """
    将理财持仓部分或全部转出至活期账户，按持有天数结算收益。

    Args:
        payload: 请求体（产品 ID、转出金额，留空为全额）。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 转出结果（本金、收益、最新余额）。
    """
    with get_db_cursor() as cursor:
        # 涉及资金变动：校验交易密码
        _verify_trade_password(cursor, user, payload.password)
        cursor.execute(
            """
            SELECT h.*, p.code, p.name, p.risk_level, p.expected_return_rate, p.lock_days
            FROM wealth_holdings h JOIN wealth_products p ON h.product_id = p.id
            WHERE h.user_id = %s AND h.product_id = %s
            """,
            (user["id"], payload.product_id),
        )
        holding: Optional[Dict[str, Any]] = cursor.fetchone()
        if holding is None or float(holding["amount"]) <= 0:
            raise HTTPException(status_code=404, detail="您未持有该理财产品。")
        holding = normalize_row(holding)

        # 确定转出本金
        redeem_amount: float = round_money(payload.amount) if payload.amount else holding["amount"]
        if redeem_amount > holding["amount"]:
            raise HTTPException(status_code=400, detail=f"转出金额超过持有本金 ¥{holding['amount']:,.2f}。")

        held_days: int = max(0, (datetime.now() - parse_dt(holding["purchased_at"])).days)
        profit: float = _estimate_wealth_profit(
            redeem_amount, holding["expected_return_rate"], held_days,
            holding["risk_level"], holding["lock_days"], holding["id"] * 1000 + held_days,
        )
        # 高风险产品亏损时，确保最多亏损本金的 30%（仿真保护）
        profit = max(profit, -redeem_amount * 0.3)
        total_back: float = round_money(redeem_amount + profit)

        cursor.execute(
            "UPDATE wealth_holdings SET amount = amount - %s, accumulated_profit = accumulated_profit + %s, "
            "updated_at = %s WHERE id = %s AND amount >= %s",
            (redeem_amount, profit, now_str(), holding["id"], redeem_amount),
        )
        if cursor.rowcount != 1:
            raise HTTPException(status_code=409, detail="持仓已变化，请刷新后重试。")
        credit_balance(cursor, user["id"], total_back)
        new_balance: float = fetch_balance(cursor, user["id"])
        record_transaction(cursor, user["id"], "WEALTH_REDEEM", total_back, new_balance, holding["code"],
                           f"理财转出：{holding['name']}（收益 ¥{profit:.2f}）")

    return {
        "message": f"已转出 {holding['name']} 本金 ¥{redeem_amount:,.2f}，收益 ¥{profit:,.2f}，合计 ¥{total_back:,.2f} 到账活期。",
        "principal": redeem_amount,
        "profit": profit,
        "balance": new_balance,
    }


# ======================================================================
# 四、转账
# ======================================================================
@router.get("/transfer/verify", summary="转账前核验收款账号")
def verify_target_account(
    card_number: str = Query(..., min_length=4, description="收款卡号"),
    user: Dict[str, Any] = Depends(_require_customer),
) -> Dict[str, Any]:
    """
    通过哈希索引核验收款账号是否存在且可收款，返回脱敏户名供用户确认。

    Args:
        card_number: 收款方卡号。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 核验结果（是否有效、脱敏户名、提示信息）。
    """
    target: Optional[Dict[str, Any]] = seed_service.card_hash_index.get(card_number.strip())
    if target is None or target["role"] != "customer":
        return {"valid": False, "message": "收款账号不存在，请输入正确的账号。"}
    if target["card_number"] == user["card_number"]:
        return {"valid": False, "message": "不能向本人账户转账。"}
    return {"valid": True, "masked_name": mask_name(target["username"]), "message": "账号核验通过"}


@router.post("/transfer", summary="行内转账")
def transfer(payload: TransferRequest, user: Dict[str, Any] = Depends(_require_customer)) -> Dict[str, Any]:
    """
    行内转账：依次检查收款账号、本人转账、冻结状态、交易密码、单笔/单日限额与余额，
    在同一数据库事务中完成扣款、入账与双方流水记录，保证原子性。

    Args:
        payload: 请求体（收款卡号、金额、备注、交易密码）。
        user: 当前储户。

    Returns:
        Dict[str, Any]: 转账结果与最新余额。
    """
    target_card: str = payload.target_card_number.strip()
    amount: float = round_money(payload.amount)

    # 条件 1：金额合法性与单笔限额
    if amount <= 0:
        raise HTTPException(status_code=400, detail="转账金额必须大于 0。")
    if amount > SINGLE_TRANSFER_LIMIT:
        raise HTTPException(status_code=400, detail=f"单笔转账金额不得超过 ¥{SINGLE_TRANSFER_LIMIT:,.0f}。")
    # 条件 2：不能转给自己
    if target_card == user["card_number"]:
        raise HTTPException(status_code=400, detail="不能向本人账户转账。")
    # 条件 3：收款账号存在性（哈希索引 O(1) 检索）
    target_index: Optional[Dict[str, Any]] = seed_service.card_hash_index.get(target_card)
    if target_index is None or target_index["role"] != "customer":
        raise HTTPException(status_code=404, detail="收款账号不存在，请输入正确的账号。")

    with get_db_cursor() as cursor:
        cursor.execute("SELECT password_hash FROM users WHERE id = %s", (user["id"],))
        pw_row: Dict[str, Any] = cursor.fetchone() or {}
        # 条件 4：交易密码校验（密文文件解密比对 + 哈希校验）
        _, vault_ok = credential_vault.verify_credential_from_file(user["card_number"], payload.password)
        if not (vault_ok and verify_password(payload.password, pw_row.get("password_hash", ""))):
            raise HTTPException(status_code=401, detail="交易密码错误，转账未执行。")

        cursor.execute("SELECT id, username, is_frozen FROM users WHERE card_number = %s", (target_card,))
        target: Optional[Dict[str, Any]] = cursor.fetchone()
        if target is None:
            raise HTTPException(status_code=404, detail="收款账号不存在。")
        # 条件 5：收款账户状态
        if bool(target["is_frozen"]):
            raise HTTPException(status_code=400, detail="收款账户已冻结，暂无法收款。")

        # 条件 6：单日累计转账限额
        today_start: str = datetime.now().strftime("%Y-%m-%d 00:00:00")
        cursor.execute(
            "SELECT COALESCE(SUM(-amount), 0) AS total FROM transactions "
            "WHERE user_id = %s AND tx_type = 'TRANSFER_OUT' AND created_at >= %s",
            (user["id"], today_start),
        )
        today_total: float = round_money((cursor.fetchone() or {"total": 0})["total"])
        if today_total + amount > DAILY_TRANSFER_LIMIT:
            raise HTTPException(
                status_code=400,
                detail=f"超出单日转账限额 ¥{DAILY_TRANSFER_LIMIT:,.0f}（今日已转 ¥{today_total:,.2f}）。",
            )

        # 条件 7：余额充足（原子条件扣款）
        if not debit_balance(cursor, user["id"], amount):
            raise HTTPException(status_code=400, detail="账户余额不足，转账失败。")
        credit_balance(cursor, target["id"], amount)

        # 双方各记录一条流水
        my_balance: float = fetch_balance(cursor, user["id"])
        target_balance: float = fetch_balance(cursor, target["id"])
        record_transaction(cursor, user["id"], "TRANSFER_OUT", -amount, my_balance, target_card,
                           f"转账给 {mask_name(target['username'])}：{payload.remark}")
        record_transaction(cursor, target["id"], "TRANSFER_IN", amount, target_balance, user["card_number"],
                           f"来自 {mask_name(user['username'])} 的转账：{payload.remark}")

    return {
        "message": f"转账成功！已向 {mask_name(target['username'])}（{target_card}）转出 ¥{amount:,.2f}。",
        "balance": my_balance,
    }
