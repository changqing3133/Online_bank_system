# -*- coding: utf-8 -*-
"""
模块名称: test_banking_system.py
模块功能: 网上银行仿真系统全流程自动化单元测试与集成测试，
          覆盖全部自研数据结构/算法以及课题的 8 项基本要求 + 2 项选做要求。
运行方式: 在 backend 目录下执行  python -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# 将 backend 目录加入模块检索路径
BACKEND_DIR: Path = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 在导入 app 前配置临时隔离数据库与密文文件路径，避免污染正式运行数据
_TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["DB_TYPE"] = "sqlite"
os.environ["SQLITE_PATH"] = str(Path(_TEMP_DIR.name) / "test_bank.db")
os.environ["CREDENTIAL_VAULT_PATH"] = str(Path(_TEMP_DIR.name) / "test_credentials.enc")

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.algorithms.crypto_vault import EncryptedCredentialVault, credential_vault
from app.algorithms.forecasting import forecast_account_balance
from app.algorithms.hash_index import ChainingHashTable
from app.algorithms.sorting import merge_sort, quick_sort
from app.core.database import init_database_schema
from app.core.security import get_current_user
from app.routers import admin, auth, customer
from app.schemas import models as schemas
from app.services import seed_service


def _auth_user(token: str):
    """
    辅助函数：根据 JWT 令牌解析当前登录用户字典。

    Args:
        token: 登录接口返回的 JWT 字符串。

    Returns:
        Dict[str, Any]: 当前用户信息字典。
    """
    return get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))


class TestAlgorithms(unittest.TestCase):
    """核心数据结构与算法单元测试。"""

    def test_chaining_hash_table_crud_and_resize(self) -> None:
        """验证链地址法哈希表的插入、扩容、检索与删除功能。"""
        # 使用较小初始容量强制触发动态 2 倍扩容
        table: ChainingHashTable = ChainingHashTable(initial_capacity=16)
        for i in range(60):
            table.put(f"622202{i:06d}", {"idx": i})
        self.assertEqual(len(table), 60)
        self.assertEqual(table.get("622202000042")["idx"], 42)
        self.assertIsNone(table.get("622202999999"))
        self.assertTrue(table.delete("622202000042"))
        self.assertIsNone(table.get("622202000042"))
        self.assertEqual(len(table), 59)

    def test_merge_sort_and_quick_sort(self) -> None:
        """验证归并排序稳定性与快速排序正确性。"""
        data = [
            {"k": 2, "tag": "a"},
            {"k": 1, "tag": "b"},
            {"k": 2, "tag": "c"},
            {"k": 3, "tag": "d"},
        ]
        # 归并排序必须保持相同键值的相对顺序 (a 在 c 之前)
        merged = merge_sort(data, key_func=lambda x: x["k"])
        self.assertEqual([x["tag"] for x in merged], ["b", "a", "c", "d"])

        # 快速排序降序校验
        qsorted = quick_sort([5, 1, 9, 3, 5, 2], key_func=lambda x: x, reverse=True)
        self.assertEqual(qsorted, [9, 5, 5, 3, 2, 1])

    def test_encrypted_credential_vault_no_plaintext(self) -> None:
        """验证【选做2】密文文件磁盘上不含明文卡号与密码，且加解密校验准确。"""
        vault_file = Path(_TEMP_DIR.name) / "unit_vault.enc"
        vault = EncryptedCredentialVault(vault_path=str(vault_file))
        vault.save_credentials(
            [{"card_number": "622202888888", "password": "MySecretPassword!", "role": "customer", "username": "测试"}]
        )
        # 确认磁盘文件中不出现任何明文敏感信息
        raw_text = vault_file.read_text(encoding="utf-8", errors="ignore")
        self.assertNotIn("622202888888", raw_text)
        self.assertNotIn("MySecretPassword!", raw_text)

        # 验证解密比对结果
        self.assertEqual(vault.verify_credential_from_file("622202888888", "MySecretPassword!"), (True, True))
        self.assertEqual(vault.verify_credential_from_file("622202888888", "wrong"), (True, False))
        self.assertEqual(vault.verify_credential_from_file("000000000000", "wrong"), (False, False))

    def test_forecasting_models(self) -> None:
        """验证【选做1】OLS 线性回归、Holt 阻尼指数平滑与 WMA 预测算法。"""
        from datetime import datetime, timedelta

        today = datetime.now()
        txs = [
            {
                "created_at": (today - timedelta(days=15 - day)).strftime("%Y-%m-%d 10:00:00"),
                "balance_after": 10000.0 + day * 500.0,
            }
            for day in range(1, 16)
        ]
        for method in ("linear", "holt", "wma"):
            report = forecast_account_balance(txs, current_balance=17500.0, horizon_days=10, method=method)
            self.assertEqual(len(report["forecast"]), 10)
            self.assertEqual(report["trend_status"], "UPWARD")
            if method in ("linear", "holt"):
                # 线性回归与 Holt 指数平滑均具备趋势外推能力
                self.assertGreater(report["predicted_end_balance"], 17500.0)
            else:
                # 加权移动平均用于平滑近期波动，预测值位于近期窗口均值附近
                self.assertGreater(report["predicted_end_balance"], 16000.0)

        # 稀疏交易回归测试：30 天前开户存 10382.37，今日单笔买理财 4000，绝不能误判成每天 -4000 导致 2 天清零
        sparse_txs = [
            {"created_at": "2026-11-08 08:00:00", "balance_after": 10382.37},
            {"created_at": "2026-12-08 09:00:00", "balance_after": 6382.37},
        ]
        for method in ("linear", "holt", "wma"):
            sparse_report = forecast_account_balance(sparse_txs, current_balance=6382.37, horizon_days=14, method=method)
            self.assertGreaterEqual(len(sparse_report["history"]), 30)
            self.assertGreater(sparse_report["daily_slope"], -500.0)
            self.assertGreater(sparse_report["forecast"][1]["predicted_balance"], 5000.0)

    def test_forecast_excludes_internal_transfers(self) -> None:
        """验证买理财 / 存定期被识别为内部划转：不制造下降趋势，且总资产口径叠加预期收益。"""
        from datetime import datetime, timedelta

        today = datetime.now()
        day0 = (today - timedelta(days=2)).strftime("%Y-%m-%d")
        # 复现真实场景：开户存 100 万，当天买入 1 万保本理财 + 20 万高风险理财
        txs = [
            {"tx_type": "DEPOSIT", "amount": 1000000.0, "balance_after": 1000000.0, "created_at": f"{day0} 10:12:31"},
            {"tx_type": "WEALTH_BUY", "amount": -10000.0, "balance_after": 990000.0, "created_at": f"{day0} 10:14:15"},
            {"tx_type": "WEALTH_BUY", "amount": -200000.0, "balance_after": 790000.0, "created_at": f"{day0} 10:14:29"},
        ]
        positions = [
            {"kind": "wealth", "name": "保本理财", "principal": 10000.0, "annual_rate": 0.0235},
            {"kind": "wealth", "name": "高风险理财", "principal": 200000.0, "annual_rate": 0.115},
        ]
        total = forecast_account_balance(txs, 790000.0, 14, "linear", scope="total", positions=positions)
        # 内部划转被识别，收支趋势为 0，序列无波动时 R² 返回 None 而非误导性的 1
        self.assertEqual(total["excluded_internal_count"], 2)
        self.assertEqual(total["daily_slope"], 0.0)
        self.assertIsNone(total["r_squared"])
        # 总资产 = 79 万活期 + 21 万理财本金，14 天按预期年化计提收益约 ¥891
        self.assertAlmostEqual(total["current_balance"], 1000000.0, places=2)
        expected_yield = (10000 * 0.0235 + 200000 * 0.115) / 365 * 14
        self.assertAlmostEqual(total["predicted_change"], expected_yield, delta=1.0)
        # 无波动账户的置信带应很窄（不再出现 ±1.2 万的宽带）
        last = total["forecast"][-1]
        self.assertLess(last["upper_bound"] - last["lower_bound"], 10000.0)

        demand = forecast_account_balance(txs, 790000.0, 14, "holt", scope="demand", positions=positions)
        self.assertAlmostEqual(demand["predicted_end_balance"], 790000.0, places=2)

    def test_forecast_fixed_deposit_maturity_inflow(self) -> None:
        """验证活期口径在定期到期日计入本金 + 利息回款。"""
        from datetime import datetime, timedelta

        today = datetime.now()
        txs = [
            {"tx_type": "DEPOSIT", "amount": 50000.0, "balance_after": 50000.0,
             "created_at": (today - timedelta(days=5)).strftime("%Y-%m-%d 09:00:00")},
            {"tx_type": "FIXED_IN", "amount": -20000.0, "balance_after": 30000.0,
             "created_at": (today - timedelta(days=5)).strftime("%Y-%m-%d 09:30:00")},
        ]
        positions = [{
            "kind": "fixed", "name": "半年期整存整取", "principal": 20000.0, "annual_rate": 0.0165,
            "term_months": 6, "maturity_date": (today + timedelta(days=3)).strftime("%Y-%m-%d 09:30:00"),
        }]
        demand = forecast_account_balance(txs, 30000.0, 7, "linear", scope="demand", positions=positions)
        self.assertEqual(len(demand["maturity_events"]), 1)
        payout = 20000.0 * (1 + 0.0165 * 6 / 12)
        self.assertAlmostEqual(demand["forecast"][-1]["predicted_balance"], 30000.0 + payout, delta=1.0)
        self.assertAlmostEqual(demand["forecast"][0]["predicted_balance"], 30000.0, delta=1.0)


class TestOnlineBankingIntegration(unittest.TestCase):
    """网上银行全业务流程集成测试。"""

    @classmethod
    def setUpClass(cls) -> None:
        """初始化测试数据库与 120 名储户演示数据。"""
        init_database_schema()
        seed_service.seed_initial_data()

    def test_01_seed_more_than_100_customers_and_vault(self) -> None:
        """验证储户人数 > 100 人，且全部凭证已加密写入密文文件。"""
        overview = admin.get_overview()
        self.assertGreaterEqual(overview["customer_count"], 120)
        audit = admin.get_vault_audit()
        self.assertTrue(audit["exists"])
        self.assertGreaterEqual(audit["record_count"], 122)

    def test_02_login_freeze_and_admin_unfreeze(self) -> None:
        """验证连续 3 次输错密码冻结账号，以及管理员解冻恢复登录。"""
        card = "622202000010"
        for expected_status in (401, 401, 423):
            with self.assertRaises(HTTPException) as ctx:
                auth.login(schemas.LoginRequest(card_number=card, password="wrong_password"))
            self.assertEqual(ctx.exception.status_code, expected_status)

        # 冻结后即使输入正确密码也必须被拒绝
        with self.assertRaises(HTTPException) as ctx:
            auth.login(schemas.LoginRequest(card_number=card, password="123456"))
        self.assertEqual(ctx.exception.status_code, 423)

        # 管理员查询冻结列表并解冻
        frozen_list = admin.list_customers(keyword=card, status_filter="frozen", sort_by="card", order="asc", page=1, page_size=10)
        self.assertEqual(frozen_list["total"], 1)
        admin.unfreeze_customer(frozen_list["items"][0]["id"])

        # 解冻后登录恢复正常
        res = auth.login(schemas.LoginRequest(card_number=card, password="123456"))
        self.assertIn("access_token", res)

    def test_03_change_password_and_logout(self) -> None:
        """验证登录后修改密码（同步密文文件）以及安全退出使令牌失效。"""
        card = "622202000011"
        tok = auth.login(schemas.LoginRequest(card_number=card, password="123456"))["access_token"]
        auth.change_password(
            schemas.ChangePasswordRequest(old_password="123456", new_password="newpass789"),
            _auth_user(tok),
        )
        # 密文文件必须同步更新
        self.assertEqual(credential_vault.verify_credential_from_file(card, "newpass789"), (True, True))

        # 退出系统后原令牌立即失效
        auth.logout(_auth_user(tok))
        with self.assertRaises(HTTPException) as ctx:
            _auth_user(tok)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_04_fixed_deposit_wealth_and_transfer(self) -> None:
        """验证定活期互转、四类风险理财买卖与行内转账业务。"""
        tok = auth.login(schemas.LoginRequest(card_number="622202000001", password="123456"))["access_token"]

        # 1. 定活期互转：检查半年/一年/三年/五年 4 档产品 + 交易密码验证
        plans = customer.list_fixed_plans(_auth_user(tok))
        self.assertEqual([p["term_months"] for p in plans], [6, 12, 36, 60])
        with self.assertRaises(HTTPException) as ctx:
            customer.create_fixed_deposit(
                schemas.FixedDepositCreateRequest(plan_id=plans[1]["id"], amount=2000.0, password="wrongpw"),
                _auth_user(tok),
            )
        self.assertEqual(ctx.exception.status_code, 401)
        dep_res = customer.create_fixed_deposit(
            schemas.FixedDepositCreateRequest(plan_id=plans[1]["id"], amount=2000.0, password="123456"),
            _auth_user(tok),
        )
        redeem_res = customer.redeem_fixed_deposit(
            dep_res["deposit_id"],
            schemas.FixedDepositRedeemRequest(password="123456"),
            _auth_user(tok),
        )
        self.assertEqual(redeem_res["principal"], 2000.0)

        # 2. 理财产品：覆盖保本收益、低风险、中风险、高风险四类 + 交易密码验证
        all_products = customer.list_wealth_products(risk_level=None, sort_by="rate", order="desc", user=_auth_user(tok))
        risk_set = {p["risk_level"] for p in all_products["items"]}
        self.assertEqual(risk_set, {"PRINCIPAL_PROTECTED", "LOW", "MEDIUM", "HIGH"})

        target_prod = all_products["items"][0]
        with self.assertRaises(HTTPException) as ctx:
            customer.buy_wealth_product(
                schemas.WealthBuyRequest(product_id=target_prod["id"], amount=target_prod["min_purchase"], password="wrongpw"),
                _auth_user(tok),
            )
        self.assertEqual(ctx.exception.status_code, 401)
        customer.buy_wealth_product(
            schemas.WealthBuyRequest(product_id=target_prod["id"], amount=target_prod["min_purchase"], password="123456"),
            _auth_user(tok),
        )
        w_redeem = customer.redeem_wealth_product(
            schemas.WealthRedeemRequest(product_id=target_prod["id"], amount=None, password="123456"),
            _auth_user(tok),
        )
        self.assertEqual(w_redeem["principal"], target_prod["min_purchase"])

        # 3. 交易历史按月份与收支方向查询 + 月度收支汇总统计
        tx_all = customer.list_transactions(
            tx_type=None, month=None, direction=None, sort_by="time", order="desc", limit=100, user=_auth_user(tok)
        )
        self.assertGreater(len(tx_all["available_months"]), 0)
        cur_month = tx_all["available_months"][0]
        tx_month_exp = customer.list_transactions(
            tx_type=None, month=cur_month, direction="expense", sort_by="time", order="desc", limit=100, user=_auth_user(tok)
        )
        self.assertTrue(all(item["amount"] < 0 for item in tx_month_exp["items"]))
        self.assertGreater(tx_month_exp["summary"]["total_expense"], 0)
        self.assertEqual(tx_month_exp["summary"]["total_income"], 0.0)

        # 3. 转账：正常转账 + 不能转给自己 + 余额不变性校验
        before_acc = customer.get_account(_auth_user(tok))
        tf_res = customer.transfer(
            schemas.TransferRequest(target_card_number="622202000002", amount=500.0, password="123456"),
            _auth_user(tok),
        )
        self.assertAlmostEqual(tf_res["balance"], before_acc["balance"] - 500.0, places=2)

        with self.assertRaises(HTTPException):
            customer.transfer(
                schemas.TransferRequest(target_card_number="622202000001", amount=100.0, password="123456"),
                _auth_user(tok),
            )

        # 4. 余额预测分析
        fc = customer.get_forecast(days=14, method="linear", user=_auth_user(tok))
        self.assertEqual(len(fc["forecast"]), 14)

    def test_05_self_service_register_and_check_card(self) -> None:
        """验证网页端自助注册：检测卡号是否已注册、两次密码一致性校验及注册后立即登录。"""
        # 已存在卡号应返回 registered=True
        self.assertTrue(auth.check_card_registered("622202000001")["registered"])
        new_card = "622202999001"
        self.assertFalse(auth.check_card_registered(new_card)["registered"])

        # 两次密码不一致必须报错 400
        with self.assertRaises(HTTPException) as ctx:
            auth.register_customer(
                schemas.RegisterRequest(
                    card_number=new_card,
                    username="新储户",
                    phone="13800138000",
                    password="password1",
                    confirm_password="password2",
                )
            )
        self.assertEqual(ctx.exception.status_code, 400)

        # 正常注册并同步写入数据库、密文文件与哈希索引（自助开户初始余额必须为 0）
        reg_res = auth.register_customer(
            schemas.RegisterRequest(
                card_number=new_card,
                username="新储户",
                phone="13800138000",
                password="password1",
                confirm_password="password1",
            )
        )
        self.assertEqual(reg_res["card_number"], new_card)
        self.assertTrue(auth.check_card_registered(new_card)["registered"])

        # 重复注册同一卡号必须报错 409
        with self.assertRaises(HTTPException) as ctx:
            auth.register_customer(
                schemas.RegisterRequest(
                    card_number=new_card,
                    username="重复储户",
                    password="password1",
                    confirm_password="password1",
                )
            )
        self.assertEqual(ctx.exception.status_code, 409)

        # 注册后应可直接登录，初始余额为 0，由管理员柜台存入 5000 后到账
        login_res = auth.login(schemas.LoginRequest(card_number=new_card, password="password1"))
        acc = customer.get_account(_auth_user(login_res["access_token"]))
        self.assertAlmostEqual(acc["balance"], 0.0, places=2)
        admin.adjust_customer_balance(
            reg_res["id"],
            schemas.AdminAdjustBalanceRequest(amount=5000.0, remark="管理员柜台存入"),
        )
        acc_after = customer.get_account(_auth_user(login_res["access_token"]))
        self.assertAlmostEqual(acc_after["balance"], 5000.0, places=2)


if __name__ == "__main__":
    unittest.main()
