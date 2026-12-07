# -*- coding: utf-8 -*-
"""
模块名称: config.py
模块功能: 集中管理网上银行仿真系统的运行配置，包括数据库连接参数、
          JWT 身份认证密钥、账号冻结阈值以及密文凭证文件路径。
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 项目后端根目录路径，用于定位数据文件与前端静态资源
BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent

# 依次加载项目根目录与 backend 目录下的 .env 环境变量文件
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv(BASE_DIR / ".env")

# 前端静态资源目录路径
FRONTEND_DIR: Path = BASE_DIR.parent / "frontend"

# 本地数据目录路径，用于存放 SQLite 数据库及密文凭证文件
DATA_DIR: Path = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


class Settings:
    """
    系统全局配置类。

    封装应用元信息、数据库引擎配置、安全策略配置与加密文件路径，
    支持通过环境变量动态覆盖，便于在本地开发与 Docker 容器间无缝切换。
    """

    # 系统名称，用于 API 文档标题与前端显示
    APP_NAME: str = os.getenv("APP_NAME", "星辰网上银行仿真系统")

    # 系统版本号
    APP_VERSION: str = os.getenv("APP_VERSION", "1.0.0")

    # 数据库引擎类型：支持 "mysql"（Docker/生产环境）与 "sqlite"（本地免安装演示环境）
    DB_TYPE: str = os.getenv("DB_TYPE", "sqlite").lower()

    # MySQL 主机地址
    MYSQL_HOST: str = os.getenv("MYSQL_HOST", "127.0.0.1")

    # MySQL 监听端口
    MYSQL_PORT: int = int(os.getenv("MYSQL_PORT", "3306"))

    # MySQL 登录用户名
    MYSQL_USER: str = os.getenv("MYSQL_USER", "bank_user")

    # MySQL 登录密码
    MYSQL_PASSWORD: str = os.getenv("MYSQL_PASSWORD", "bank_pass_2026")

    # MySQL 目标数据库名称
    MYSQL_DATABASE: str = os.getenv("MYSQL_DATABASE", "online_bank_db")

    # 本地 SQLite 数据库文件路径（当 DB_TYPE == "sqlite" 时使用）
    SQLITE_PATH: str = os.getenv("SQLITE_PATH", str(DATA_DIR / "online_bank.db"))

    # JWT 令牌签名密钥（生产环境应通过环境变量注入高强度随机串）
    JWT_SECRET_KEY: str = os.getenv(
        "JWT_SECRET_KEY",
        "online-bank-jwt-super-secret-key-2026-algorithm-design",
    )

    # JWT 签名算法名称
    JWT_ALGORITHM: str = "HS256"

    # JWT 令牌有效期（单位：分钟）
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "240"))

    # 密码连续输入错误触发账号冻结的最大次数
    MAX_LOGIN_FAILURES: int = int(os.getenv("MAX_LOGIN_FAILURES", "3"))

    # 【选做2】密文凭证文件保存路径，用于以密文形式存储卡号与密码
    CREDENTIAL_VAULT_PATH: str = os.getenv(
        "CREDENTIAL_VAULT_PATH",
        str(DATA_DIR / "credentials.enc"),
    )

    # 【选做2】对称加密主口令，配合 PBKDF2 派生 AES/Fernet 加密密钥
    VAULT_MASTER_SECRET: str = os.getenv(
        "VAULT_MASTER_SECRET",
        "starbank-aes-vault-master-secret-2026",
    )

    # 活期存款年化基准利率（用于定期提前支取折算活期利息）
    DEMAND_ANNUAL_RATE: float = 0.0035


# 全局唯一配置实例，供各业务模块导入使用
settings: Settings = Settings()
