# -*- coding: utf-8 -*-
"""
模块名称: models.py
模块功能: 定义 FastAPI 接口的 Pydantic 请求参数校验模型，确保所有入参符合业务范围与类型约束。
"""

from typing import Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """用户登录请求模型。"""

    # 银行卡号或管理员登录账号
    card_number: str = Field(..., min_length=4, max_length=32, description="银行卡号或管理员账号")
    # 明文登录密码
    password: str = Field(..., min_length=4, max_length=64, description="登录密码")


class RegisterRequest(BaseModel):
    """储户网页端自助注册开户请求模型。"""

    # 拟注册的银行卡号
    card_number: str = Field(..., min_length=6, max_length=32, description="银行卡号（至少6位）")
    # 储户真实姓名
    username: str = Field(..., min_length=1, max_length=64, description="储户姓名")
    # 预留手机号（选填）
    phone: str = Field(default="", max_length=32, description="预留手机号")
    # 登录密码
    password: str = Field(..., min_length=6, max_length=64, description="登录密码（至少6位）")
    # 二次确认密码，用于防误输校验
    confirm_password: str = Field(..., min_length=6, max_length=64, description="确认登录密码")


class ChangePasswordRequest(BaseModel):
    """用户修改自身登录密码请求模型。"""

    # 当前正在使用的原密码
    old_password: str = Field(..., min_length=4, max_length=64, description="原密码")
    # 准备设置的新密码
    new_password: str = Field(..., min_length=6, max_length=64, description="新密码（至少6位）")


class FixedDepositCreateRequest(BaseModel):
    """活期转定期（购买定期存款产品）请求模型。"""

    # 所选定期方案 ID（对应半年、一年、三年或五年期方案）
    plan_id: int = Field(..., gt=0, description="定期存款方案ID")
    # 拟转入定期的本金金额（元）
    amount: float = Field(..., gt=0, description="存入本金（元）")
    # 交易密码（涉及资金变动前二次验证身份）
    password: str = Field(..., min_length=4, max_length=64, description="交易密码（登录密码）")


class FixedDepositRedeemRequest(BaseModel):
    """定期转活期（提前支取/到期赎回）请求模型。"""

    # 交易密码（涉及资金变动前二次验证身份）
    password: str = Field(..., min_length=4, max_length=64, description="交易密码（登录密码）")


class WealthBuyRequest(BaseModel):
    """购买理财产品请求模型。"""

    # 目标理财产品 ID
    product_id: int = Field(..., gt=0, description="理财产品ID")
    # 购买金额（元）
    amount: float = Field(..., gt=0, description="购买金额（元）")
    # 交易密码（涉及资金变动前二次验证身份）
    password: str = Field(..., min_length=4, max_length=64, description="交易密码（登录密码）")


class WealthRedeemRequest(BaseModel):
    """理财产品转出（赎回至活期）请求模型。"""

    # 待转出的理财产品 ID
    product_id: int = Field(..., gt=0, description="理财产品ID")
    # 转出金额（元）；若传 None 则表示全额转出
    amount: Optional[float] = Field(default=None, gt=0, description="转出金额（留空则全额转出）")
    # 交易密码（涉及资金变动前二次验证身份）
    password: str = Field(..., min_length=4, max_length=64, description="交易密码（登录密码）")


class TransferRequest(BaseModel):
    """行内转账汇款请求模型。"""

    # 收款方银行卡号
    target_card_number: str = Field(..., min_length=4, max_length=32, description="收款人卡号")
    # 转账金额（元）
    amount: float = Field(..., gt=0, description="转账金额（元）")
    # 可选的转账附言备注
    remark: str = Field(default="网上银行转账", max_length=120, description="转账备注")
    # 交易密码（转账前二次验证身份）
    password: str = Field(..., min_length=4, max_length=64, description="交易密码（登录密码）")


class AdminResetPasswordRequest(BaseModel):
    """管理员重置储户密码请求模型。"""

    # 重置后的新密码
    new_password: str = Field(default="123456", min_length=6, max_length=64, description="新密码")


class AdminAdjustBalanceRequest(BaseModel):
    """管理员柜台存取款（调账）请求模型。"""

    # 调整金额：正数表示存入，负数表示支取
    amount: float = Field(..., description="调整金额（正数存入，负数支取）")
    # 调账说明
    remark: str = Field(default="柜台现金存取", max_length=120, description="调账备注")


class AdminCreateCustomerRequest(BaseModel):
    """管理员新增储户开户请求模型。"""

    # 新储户银行卡号
    card_number: str = Field(..., min_length=6, max_length=32, description="银行卡号")
    # 新储户真实姓名
    username: str = Field(..., min_length=1, max_length=64, description="储户姓名")
    # 初始登录密码
    password: str = Field(default="123456", min_length=6, max_length=64, description="初始密码")
    # 开户初始活期存款金额（元）
    initial_balance: float = Field(default=10000.0, ge=0, description="初始活期余额（元）")
    # 预留联系手机号
    phone: str = Field(default="", max_length=32, description="预留手机号")


class AdminFixedPlanRequest(BaseModel):
    """管理员新增或更新定期存款方案请求模型。"""

    # 方案名称（如：二年期定期存款）
    name: str = Field(..., min_length=2, max_length=64, description="定期方案名称")
    # 存期（月）
    term_months: int = Field(..., gt=0, le=120, description="存期（月）")
    # 年化利率（小数，如 0.025 表示 2.5%）
    annual_rate: float = Field(..., gt=0, lt=0.5, description="年化利率（小数）")
    # 起存金额（元）
    min_amount: float = Field(default=100.0, ge=0, description="最低起存金额")
    # 方案说明
    description: str = Field(default="", max_length=255, description="产品描述")
    # 是否上架
    is_active: bool = Field(default=True, description="是否上架")


class AdminWealthProductRequest(BaseModel):
    """管理员新增或更新理财产品请求模型。"""

    # 理财产品唯一编码
    code: str = Field(..., min_length=2, max_length=32, description="产品编码")
    # 理财产品名称
    name: str = Field(..., min_length=2, max_length=100, description="产品名称")
    # 风险等级：PRINCIPAL_PROTECTED / LOW / MEDIUM / HIGH
    risk_level: str = Field(..., description="风险等级")
    # 预期年化收益率（小数，如 0.042 表示 4.2%）
    expected_return_rate: float = Field(..., gt=0, lt=1.0, description="预期年化收益率")
    # 起购金额（元）
    min_purchase: float = Field(default=1000.0, ge=0, description="起购金额（元）")
    # 建议持有天数
    lock_days: int = Field(default=0, ge=0, description="建议持有天数")
    # 产品特点描述
    description: str = Field(default="", max_length=500, description="产品说明")
    # 是否在售
    is_active: bool = Field(default=True, description="是否在售")
