# -*- coding: utf-8 -*-
"""
模块名称: ledger.py
模块功能: 账务公共工具函数集合，包括当前时间格式化、金额精度处理、
          数据库行字段类型规整以及统一的交易流水记账函数。
"""

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict

from app.core.database import DatabaseCursorWrapper

# 交易类型编码 -> 中文名称映射表，供前端展示历史记录使用
TX_TYPE_LABELS: Dict[str, str] = {
    "DEPOSIT": "存入",
    "WITHDRAW": "支取",
    "TRANSFER_OUT": "转账转出",
    "TRANSFER_IN": "转账转入",
    "FIXED_IN": "活期转定期",
    "FIXED_OUT": "定期转活期",
    "WEALTH_BUY": "购买理财",
    "WEALTH_REDEEM": "理财转出",
    "PASSWORD_CHANGE": "修改密码",
    "ADMIN_ADJUST": "柜台调账",
}

# 理财产品风险等级编码 -> 中文名称映射表
RISK_LEVEL_LABELS: Dict[str, str] = {
    "PRINCIPAL_PROTECTED": "保本收益",
    "LOW": "低风险",
    "MEDIUM": "中风险",
    "HIGH": "高风险",
}

# 风险等级排序权重（用于按风险由低到高排序）
RISK_LEVEL_ORDER: Dict[str, int] = {
    "PRINCIPAL_PROTECTED": 0,
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
}


def now_str() -> str:
    """
    获取当前本地时间的标准字符串表示。

    Args:
        无

    Returns:
        str: 形如 "2026-12-07 09:00:00" 的时间字符串。
    """
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def round_money(value: Any) -> float:
    """
    将任意数值按“四舍五入”规则保留两位小数，避免浮点误差累积。

    Args:
        value: 待处理的金额（float / int / Decimal / str）。

    Returns:
        float: 保留两位小数后的金额。
    """
    # 先转字符串再构造 Decimal，避免二进制浮点表示误差
    decimal_value: Decimal = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(decimal_value)


def normalize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """
    规整数据库返回的单行记录：Decimal 转 float、datetime 转字符串，
    使 MySQL 与 SQLite 两种引擎返回的数据格式完全一致。

    Args:
        row: 数据库返回的原始字典行。

    Returns:
        Dict[str, Any]: 字段类型统一后的新字典。
    """
    result: Dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, Decimal):
            result[key] = float(value)
        elif isinstance(value, datetime):
            result[key] = value.strftime("%Y-%m-%d %H:%M:%S")
        else:
            result[key] = value
    return result


def parse_dt(raw_value: Any) -> datetime:
    """
    将数据库中的时间字段解析为 datetime 对象。

    Args:
        raw_value: 字符串或 datetime 类型的时间值。

    Returns:
        datetime: 解析得到的时间对象；解析失败时返回当前时间。
    """
    if isinstance(raw_value, datetime):
        return raw_value
    try:
        return datetime.strptime(str(raw_value)[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return datetime.now()


def record_transaction(
    cursor: DatabaseCursorWrapper,
    user_id: int,
    tx_type: str,
    amount: float,
    balance_after: float,
    counterparty: str = "",
    remark: str = "",
) -> int:
    """
    在同一数据库事务内写入一条账户交易历史流水。

    Args:
        cursor: 当前事务中的数据库游标包装对象。
        user_id: 发生交易的用户 ID。
        tx_type: 交易类型编码（见 TX_TYPE_LABELS）。
        amount: 变动金额（流入为正，流出为负）。
        balance_after: 交易完成后的活期余额快照。
        counterparty: 对方卡号或关联产品编码。
        remark: 交易摘要说明。

    Returns:
        int: 新插入流水记录的主键 ID。
    """
    cursor.execute(
        """
        INSERT INTO transactions
            (user_id, tx_type, amount, balance_after, counterparty_card, remark, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (user_id, tx_type, round_money(amount), round_money(balance_after), counterparty, remark, now_str()),
    )
    return cursor.lastrowid


def fetch_balance(cursor: DatabaseCursorWrapper, user_id: int) -> float:
    """
    查询指定用户最新的活期余额。

    Args:
        cursor: 数据库游标包装对象。
        user_id: 用户 ID。

    Returns:
        float: 当前活期余额（元）。
    """
    cursor.execute("SELECT balance FROM users WHERE id = %s", (user_id,))
    row = cursor.fetchone()
    return round_money(row["balance"]) if row else 0.0


def debit_balance(cursor: DatabaseCursorWrapper, user_id: int, amount: float) -> bool:
    """
    原子扣减活期余额：仅当余额充足时才扣款（条件更新防止并发超扣）。

    Args:
        cursor: 数据库游标包装对象。
        user_id: 被扣款用户 ID。
        amount: 扣款金额（正数）。

    Returns:
        bool: 扣款成功返回 True；余额不足返回 False。
    """
    # 关键语句：WHERE balance >= amount 保证扣款与余额检查在同一条 SQL 中原子完成
    cursor.execute(
        "UPDATE users SET balance = balance - %s WHERE id = %s AND balance >= %s",
        (round_money(amount), user_id, round_money(amount)),
    )
    return cursor.rowcount == 1


def credit_balance(cursor: DatabaseCursorWrapper, user_id: int, amount: float) -> None:
    """
    增加指定用户的活期余额。

    Args:
        cursor: 数据库游标包装对象。
        user_id: 入账用户 ID。
        amount: 入账金额（正数）。

    Returns:
        None
    """
    cursor.execute(
        "UPDATE users SET balance = balance + %s WHERE id = %s",
        (round_money(amount), user_id),
    )


def mask_name(full_name: str) -> str:
    """
    对姓名进行脱敏处理（保留姓氏，其余用 * 号代替），用于转账前核对收款人。

    Args:
        full_name: 完整姓名。

    Returns:
        str: 脱敏后的姓名，如 "林**"。
    """
    if not full_name:
        return ""
    return full_name[0] + "*" * (len(full_name) - 1)
