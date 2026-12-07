# -*- coding: utf-8 -*-
"""
模块名称: seed_service.py
模块功能: 负责系统首次启动时的基础数据初始化工作：
          1. 创建 2 名系统管理员与 120 名仿真储户（满足“储户人数大于100人”的课题要求）；
          2. 初始化半年、一年、三年、五年期 4 档定期存款方案；
          3. 初始化涵盖“保本收益、低风险、中风险、高风险”的 8 款理财产品；
          4. 为演示储户生成近 20 天的收支历史流水、示例定期存单与理财持仓，
             保证【选做1】余额预测分析一登录即可呈现清晰趋势图；
          5. 将所有用户的卡号与明文密码统一加密写入【选做2】密文凭证文件 credentials.enc，
             并同步构建内存链地址法哈希索引表。
"""

import random
from datetime import datetime, timedelta
from typing import Any, Dict, List

from app.algorithms.crypto_vault import credential_vault
from app.algorithms.hash_index import ChainingHashTable
from app.core.database import get_db_cursor
from app.core.security import hash_password

# 全局卡号内存哈希索引实例（自研链地址法哈希表，用于 O(1) 卡号检索）
card_hash_index: ChainingHashTable = ChainingHashTable(initial_capacity=256)

# 储户数量（课题要求大于 100 人）
CUSTOMER_COUNT: int = 120

# 储户默认初始密码
DEFAULT_CUSTOMER_PASSWORD: str = "123456"

# 管理员默认初始密码
DEFAULT_ADMIN_PASSWORD: str = "admin123"

# 常见中文姓氏列表，用于生成仿真储户姓名
SURNAMES: List[str] = [
    "张", "王", "李", "赵", "陈", "刘", "杨", "黄", "周", "吴",
    "徐", "孙", "胡", "朱", "高", "林", "何", "郭", "马", "罗",
]

# 常见名字列表，与姓氏组合生成姓名
GIVEN_NAMES: List[str] = [
    "伟", "芳", "娜", "敏", "静", "强", "磊", "洋", "艳", "勇",
    "军", "杰", "娟", "涛", "明", "超", "秀英", "浩然", "子涵", "思远",
    "雨桐", "宇航", "欣怡", "嘉豪", "梓萱", "俊熙", "若曦", "晨曦", "致远", "婉清",
]

# 定期存款方案初始数据（半年、一年、三年、五年期）
FIXED_PLAN_SEEDS: List[Dict[str, Any]] = [
    {"name": "半年期整存整取", "term_months": 6, "annual_rate": 0.0165, "min_amount": 100.00,
     "description": "存期 6 个月，兼顾收益与流动性，年化 1.65%。"},
    {"name": "一年期整存整取", "term_months": 12, "annual_rate": 0.0195, "min_amount": 100.00,
     "description": "存期 1 年，经典稳健定存方案，年化 1.95%。"},
    {"name": "三年期整存整取", "term_months": 36, "annual_rate": 0.0260, "min_amount": 500.00,
     "description": "存期 3 年，中长期高息定存，年化 2.60%。"},
    {"name": "五年期整存整取", "term_months": 60, "annual_rate": 0.0295, "min_amount": 1000.00,
     "description": "存期 5 年，长期保值首选，年化 2.95%。"},
]

# 理财产品初始数据（保本收益 / 低风险 / 中风险 / 高风险 各 2 款）
WEALTH_PRODUCT_SEEDS: List[Dict[str, Any]] = [
    {"code": "WP-PB01", "name": "星辰安享结构性存款1号", "risk_level": "PRINCIPAL_PROTECTED",
     "expected_return_rate": 0.0235, "min_purchase": 1000.00, "lock_days": 0,
     "description": "100% 本金保障，挂钩国债收益率，随时可转出，适合极度稳健型投资者。"},
    {"code": "WP-PB02", "name": "国债逆回购稳盈宝", "risk_level": "PRINCIPAL_PROTECTED",
     "expected_return_rate": 0.0255, "min_purchase": 500.00, "lock_days": 7,
     "description": "底层资产为高信用等级利率债，本金安全系数极高。"},
    {"code": "WP-LR01", "name": "日日薪现金管理", "risk_level": "LOW",
     "expected_return_rate": 0.0285, "min_purchase": 100.00, "lock_days": 0,
     "description": "R1 低风险货币类理财，T+0 实时申赎，百元起购。"},
    {"code": "WP-LR02", "name": "稳健纯债季季丰", "risk_level": "LOW",
     "expected_return_rate": 0.0345, "min_purchase": 1000.00, "lock_days": 30,
     "description": "R2 纯债固收策略，主投政策性金融债与 AAA 级信用债，波动极小。"},
    {"code": "WP-MR01", "name": "固收+股债平衡精选", "risk_level": "MEDIUM",
     "expected_return_rate": 0.0490, "min_purchase": 2000.00, "lock_days": 60,
     "description": "R3 中风险混合配置，80% 优质债券打底 + 20% 高股息蓝筹增强。"},
    {"code": "WP-MR02", "name": "沪深300量化增强", "risk_level": "MEDIUM",
     "expected_return_rate": 0.0620, "min_purchase": 5000.00, "lock_days": 90,
     "description": "R3 中风险多因子量化策略，力争获取稳定超额收益。"},
    {"code": "WP-HR01", "name": "人工智能先锋股票基金", "risk_level": "HIGH",
     "expected_return_rate": 0.0980, "min_purchase": 5000.00, "lock_days": 180,
     "description": "R4 高风险权益类理财，聚焦 AI 与新能源龙头，净值波动较大，可能亏损。"},
    {"code": "WP-HR02", "name": "全球科技成长 QDII", "risk_level": "HIGH",
     "expected_return_rate": 0.1150, "min_purchase": 10000.00, "lock_days": 180,
     "description": "R5 进取型全球科技配置，适合风险承受能力强的投资者。"},
]


def refresh_card_hash_index() -> None:
    """
    从数据库加载全部用户摘要，重建内存链地址法哈希索引表。

    Args:
        无

    Returns:
        None
    """
    global card_hash_index
    # 新建哈希表并逐个插入 (卡号 -> 用户摘要)
    new_index: ChainingHashTable = ChainingHashTable(initial_capacity=256)
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id, card_number, username, role, is_frozen FROM users")
        all_users: List[Dict[str, Any]] = cursor.fetchall()
    for user in all_users:
        new_index.put(user["card_number"], user)
    card_hash_index = new_index


def _generate_customer_name(index: int) -> str:
    """
    根据序号确定性地生成储户姓名。

    Args:
        index: 储户序号（从 1 开始）。

    Returns:
        str: 生成的中文姓名。
    """
    return SURNAMES[(index - 1) % len(SURNAMES)] + GIVEN_NAMES[(index * 7) % len(GIVEN_NAMES)]


def seed_initial_data() -> None:
    """
    幂等初始化演示数据与密文凭证文件。

    若数据库已有用户，则只重建哈希索引；否则全量灌入演示数据。

    Args:
        无

    Returns:
        None
    """
    with get_db_cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS cnt FROM users")
        row: Dict[str, Any] = cursor.fetchone() or {"cnt": 0}
    if int(row["cnt"]) > 0:
        refresh_card_hash_index()
        return

    # 固定随机种子，保证演示数据可复现
    rng: random.Random = random.Random(20261207)
    # 预先计算默认密码哈希，避免 120 次 bcrypt 运算拖慢初始化
    admin_pw_hash: str = hash_password(DEFAULT_ADMIN_PASSWORD)
    customer_pw_hash: str = hash_password(DEFAULT_CUSTOMER_PASSWORD)
    # 待写入密文文件的凭证列表
    vault_records: List[Dict[str, str]] = []
    # 当前时间
    now_dt: datetime = datetime.now()
    now_text: str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    with get_db_cursor() as cursor:
        # ---------- 1. 定期方案 ----------
        plan_ids: List[int] = []
        for plan in FIXED_PLAN_SEEDS:
            cursor.execute(
                "INSERT INTO fixed_deposit_plans (name, term_months, annual_rate, min_amount, description, is_active, created_at) "
                "VALUES (%s, %s, %s, %s, %s, 1, %s)",
                (plan["name"], plan["term_months"], plan["annual_rate"], plan["min_amount"],
                 plan["description"], now_text),
            )
            plan_ids.append(cursor.lastrowid)

        # ---------- 2. 理财产品 ----------
        product_ids: List[int] = []
        for prod in WEALTH_PRODUCT_SEEDS:
            cursor.execute(
                "INSERT INTO wealth_products (code, name, risk_level, expected_return_rate, min_purchase, lock_days, "
                "description, is_active, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, 1, %s)",
                (prod["code"], prod["name"], prod["risk_level"], prod["expected_return_rate"],
                 prod["min_purchase"], prod["lock_days"], prod["description"], now_text),
            )
            product_ids.append(cursor.lastrowid)

        # ---------- 3. 管理员 ----------
        for adm_card, adm_name in (("admin001", "系统总管理员"), ("admin002", "风控审计管理员")):
            cursor.execute(
                "INSERT INTO users (card_number, username, password_hash, role, balance, phone, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'admin', 0, '', %s, %s)",
                (adm_card, adm_name, admin_pw_hash, now_text, now_text),
            )
            vault_records.append({"card_number": adm_card, "password": DEFAULT_ADMIN_PASSWORD,
                                  "role": "admin", "username": adm_name})

        # ---------- 4. 120 名储户（卡号 622202000001 ~ 622202000120）----------
        # 前 3 名为固定演示账户，便于答辩展示
        featured: Dict[int, Dict[str, Any]] = {
            1: {"name": "林思远", "balance": 58600.00},
            2: {"name": "陈雨桐", "balance": 42300.00},
            3: {"name": "张浩然", "balance": 95000.00},
        }
        for idx in range(1, CUSTOMER_COUNT + 1):
            card_no: str = f"622202{idx:06d}"
            cust_name: str = featured[idx]["name"] if idx in featured else _generate_customer_name(idx)
            init_bal: float = featured[idx]["balance"] if idx in featured else round(rng.uniform(3500, 128000), 2)
            opened_at: str = (now_dt - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
            cursor.execute(
                "INSERT INTO users (card_number, username, password_hash, role, balance, phone, created_at, updated_at) "
                "VALUES (%s, %s, %s, 'customer', %s, %s, %s, %s)",
                (card_no, cust_name, customer_pw_hash, init_bal, f"139{10000000 + idx}", opened_at, now_text),
            )
            user_id: int = cursor.lastrowid
            vault_records.append({"card_number": card_no, "password": DEFAULT_CUSTOMER_PASSWORD,
                                  "role": "customer", "username": cust_name})

            if idx <= 15:
                # 为前 15 名储户生成 20 天收支流水：起始余额为当前的 72%，逐日带噪声增长并精确收敛到当前余额
                running_balance: float = round(init_bal * 0.72, 2)
                total_days: int = 20
                avg_gain: float = (init_bal - running_balance) / total_days
                for day_offset in range(total_days, 0, -1):
                    tx_time: str = (now_dt - timedelta(days=day_offset, hours=rng.randint(0, 8))).strftime(
                        "%Y-%m-%d %H:%M:%S")
                    if day_offset == 1:
                        delta: float = round(init_bal - running_balance, 2)
                    else:
                        delta = round(avg_gain + rng.uniform(-900, 1200), 2)
                    running_balance = round(running_balance + delta, 2)
                    is_income: bool = delta >= 0
                    cursor.execute(
                        "INSERT INTO transactions (user_id, tx_type, amount, balance_after, counterparty_card, remark, created_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (user_id, "DEPOSIT" if is_income else "WITHDRAW", delta, running_balance,
                         "BANK-SYS" if is_income else "POS-MERCHANT",
                         "工资/业务入账" if is_income else "日常消费支出", tx_time),
                    )
            else:
                # 其余储户写入一条开户入账流水
                cursor.execute(
                    "INSERT INTO transactions (user_id, tx_type, amount, balance_after, counterparty_card, remark, created_at) "
                    "VALUES (%s, 'DEPOSIT', %s, %s, 'BANK-OPEN', '开户初始活期存款', %s)",
                    (user_id, init_bal, init_bal, opened_at),
                )

            if idx in (1, 2):
                # 演示储户预置一笔半年期定期存单与一笔低风险理财持仓
                cursor.execute(
                    "INSERT INTO fixed_deposits (user_id, plan_id, plan_name, principal, term_months, annual_rate, "
                    "status, start_date, maturity_date) VALUES (%s, %s, '半年期整存整取', 15000, 6, 0.0165, 'ACTIVE', %s, %s)",
                    (user_id, plan_ids[0], (now_dt - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S"),
                     (now_dt + timedelta(days=138)).strftime("%Y-%m-%d %H:%M:%S")),
                )
                cursor.execute(
                    "INSERT INTO wealth_holdings (user_id, product_id, amount, accumulated_profit, purchased_at, updated_at) "
                    "VALUES (%s, %s, 8000, 0, %s, %s)",
                    (user_id, product_ids[2], (now_dt - timedelta(days=40)).strftime("%Y-%m-%d %H:%M:%S"), now_text),
                )

    # ---------- 5. 卡号与密码加密写入密文文件 ----------
    credential_vault.save_credentials(vault_records)
    # ---------- 6. 重建内存哈希索引 ----------
    refresh_card_hash_index()
