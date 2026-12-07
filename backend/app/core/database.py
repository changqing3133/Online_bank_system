# -*- coding: utf-8 -*-
"""
模块名称: database.py
模块功能: 提供统一的关系型数据库访问适配层，支持 MySQL (PyMySQL) 与本地 SQLite 双引擎，
          封装连接管理、参数占位符自动转换、事务提交/回滚以及表结构初始化。
"""

import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, Generator, List, Optional, Tuple

from app.core.config import settings

# 按需动态导入 pymysql，使本地 SQLite 演示模式不强制依赖 MySQL 驱动
try:
    import pymysql
    from pymysql.cursors import DictCursor
except ImportError:
    pymysql = None  # type: ignore
    DictCursor = None  # type: ignore


class DatabaseCursorWrapper:
    """
    数据库游标包装类。

    屏蔽 MySQL (%s) 与 SQLite (?) 在 SQL 参数占位符及字典行返回格式上的差异，
    使业务层可以使用完全一致的 SQL 语句与接口操作两种数据库。
    """

    def __init__(self, raw_cursor: Any, db_type: str) -> None:
        """
        初始化游标包装对象。

        Args:
            raw_cursor: 底层数据库驱动返回的原始游标对象。
            db_type: 当前数据库类型标识（"mysql" 或 "sqlite"）。

        Returns:
            None
        """
        # 底层原始游标引用
        self._cursor: Any = raw_cursor
        # 当前数据库引擎类型
        self._db_type: str = db_type

    def _adapt_sql(self, sql: str) -> str:
        """
        将统一书写的 %s 占位符按目标数据库语法进行适配转换。

        Args:
            sql: 使用 %s 作为参数占位符的标准 SQL 语句。

        Returns:
            str: 适配目标数据库引擎后的可执行 SQL 语句。
        """
        # SQLite 使用 ? 作为参数占位符，而 MySQL 原生支持 %s
        if self._db_type == "sqlite":
            return sql.replace("%s", "?")
        return sql

    def execute(self, sql: str, params: Tuple[Any, ...] = ()) -> "DatabaseCursorWrapper":
        """
        执行单条 SQL 语句。

        Args:
            sql: 待执行的 SQL 语句（统一使用 %s 占位符）。
            params: 绑定到占位符的参数元组，默认为空元组。

        Returns:
            DatabaseCursorWrapper: 返回当前游标包装实例以便链式调用。
        """
        # 转换 SQL 占位符并执行查询
        adapted_sql: str = self._adapt_sql(sql)
        self._cursor.execute(adapted_sql, params)
        return self

    def fetchone(self) -> Optional[Dict[str, Any]]:
        """
        获取查询结果的下一行记录，并转换为字典格式。

        Args:
            无

        Returns:
            Optional[Dict[str, Any]]: 字典形式的单条记录；若无数据则返回 None。
        """
        # 读取一行原始数据
        row: Any = self._cursor.fetchone()
        if row is None:
            return None
        # SQLite 的 sqlite3.Row 需转为标准 dict；MySQL DictCursor 已是 dict
        return dict(row)

    def fetchall(self) -> List[Dict[str, Any]]:
        """
        获取查询结果的全部记录，并转换为字典列表。

        Args:
            无

        Returns:
            List[Dict[str, Any]]: 包含所有结果行的字典列表。
        """
        # 读取全部原始行并统一转换为字典列表
        rows: Any = self._cursor.fetchall()
        return [dict(row) for row in rows]

    @property
    def lastrowid(self) -> int:
        """
        获取最近一次 INSERT 操作生成的自增主键 ID。

        Args:
            无

        Returns:
            int: 自增主键整数值。
        """
        return int(self._cursor.lastrowid or 0)

    @property
    def rowcount(self) -> int:
        """
        获取最近一次 SQL 语句影响的数据行数。

        Args:
            无

        Returns:
            int: 受影响的行数。
        """
        return int(self._cursor.rowcount)


def _create_connection() -> Any:
    """
    根据全局配置创建新的底层数据库连接对象。

    Args:
        无

    Returns:
        Any: PyMySQL 连接对象或 SQLite3 连接对象。
    """
    if settings.DB_TYPE == "mysql":
        if pymysql is None:
            raise RuntimeError("当前配置使用 MySQL，但未安装 pymysql 依赖包。")
        # 建立 MySQL 连接，启用 utf8mb4 字符集与字典游标，关闭自动提交以支持显式事务
        conn = pymysql.connect(
            host=settings.MYSQL_HOST,
            port=settings.MYSQL_PORT,
            user=settings.MYSQL_USER,
            password=settings.MYSQL_PASSWORD,
            database=settings.MYSQL_DATABASE,
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=False,
        )
        return conn

    # 本地 SQLite 模式：开启外键约束支持并配置 Row 工厂以按列名访问字段
    conn = sqlite3.connect(settings.SQLITE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def get_db_cursor() -> Generator[DatabaseCursorWrapper, None, None]:
    """
    数据库事务上下文管理器。

    进入上下文时打开连接与游标；代码块正常结束时自动 commit 提交事务；
    若抛出异常则自动 rollback 回滚事务，确保转账等核心金融操作的原子性。

    Args:
        无

    Returns:
        Generator[DatabaseCursorWrapper, None, None]: 游标包装对象生成器。
    """
    # 创建数据库连接与原始游标
    conn: Any = _create_connection()
    raw_cursor: Any = conn.cursor()
    wrapped_cursor: DatabaseCursorWrapper = DatabaseCursorWrapper(raw_cursor, settings.DB_TYPE)
    try:
        yield wrapped_cursor
        # 业务执行成功，提交事务
        conn.commit()
    except Exception:
        # 发生异常时回滚所有未提交的数据库变更
        conn.rollback()
        raise
    finally:
        # 释放游标与连接资源，防止连接泄漏
        raw_cursor.close()
        conn.close()


def init_database_schema() -> None:
    """
    初始化系统所需的全部数据库表结构。

    在应用启动时调用；若表已存在则跳过（幂等执行），
    分别兼容 MySQL 8.0 语法与 SQLite 语法。

    Args:
        无

    Returns:
        None
    """
    if settings.DB_TYPE == "mysql":
        if pymysql is None:
            raise RuntimeError("当前配置使用 MySQL，但未安装 pymysql 依赖包。请执行: pip install pymysql")
        # 启动时先连接 MySQL 服务，自动创建目标数据库（若尚不存在）
        bootstrap_conn: Any = pymysql.connect(
            host=settings.MYSQL_HOST,
            port=settings.MYSQL_PORT,
            user=settings.MYSQL_USER,
            password=settings.MYSQL_PASSWORD,
            charset="utf8mb4",
            autocommit=True,
        )
        try:
            with bootstrap_conn.cursor() as boot_cursor:
                boot_cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{settings.MYSQL_DATABASE}` "
                    "DEFAULT CHARACTER SET utf8mb4 DEFAULT COLLATE utf8mb4_unicode_ci"
                )
        finally:
            bootstrap_conn.close()

        # MySQL 表结构定义语句集合
        mysql_statements: List[str] = [
            """
            CREATE TABLE IF NOT EXISTS users (
                id INT AUTO_INCREMENT PRIMARY KEY,
                card_number VARCHAR(32) NOT NULL UNIQUE,
                username VARCHAR(64) NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                role VARCHAR(16) NOT NULL DEFAULT 'customer',
                balance DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                failed_attempts INT NOT NULL DEFAULT 0,
                is_frozen TINYINT(1) NOT NULL DEFAULT 0,
                phone VARCHAR(32) DEFAULT '',
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """,
            """
            CREATE TABLE IF NOT EXISTS fixed_deposit_plans (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(64) NOT NULL,
                term_months INT NOT NULL UNIQUE,
                annual_rate DECIMAL(6, 4) NOT NULL,
                min_amount DECIMAL(15, 2) NOT NULL DEFAULT 100.00,
                description VARCHAR(255) DEFAULT '',
                is_active TINYINT(1) NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """,
            """
            CREATE TABLE IF NOT EXISTS fixed_deposits (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                plan_id INT NOT NULL,
                plan_name VARCHAR(64) NOT NULL,
                principal DECIMAL(15, 2) NOT NULL,
                term_months INT NOT NULL,
                annual_rate DECIMAL(6, 4) NOT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
                start_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                maturity_date DATETIME NOT NULL,
                redeemed_at DATETIME NULL,
                interest_earned DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                CONSTRAINT fk_fixed_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """,
            """
            CREATE TABLE IF NOT EXISTS wealth_products (
                id INT AUTO_INCREMENT PRIMARY KEY,
                code VARCHAR(32) NOT NULL UNIQUE,
                name VARCHAR(100) NOT NULL,
                risk_level VARCHAR(32) NOT NULL,
                expected_return_rate DECIMAL(6, 4) NOT NULL,
                min_purchase DECIMAL(15, 2) NOT NULL DEFAULT 1000.00,
                lock_days INT NOT NULL DEFAULT 0,
                description VARCHAR(500) DEFAULT '',
                is_active TINYINT(1) NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """,
            """
            CREATE TABLE IF NOT EXISTS wealth_holdings (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                product_id INT NOT NULL,
                amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                accumulated_profit DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                purchased_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uk_user_product (user_id, product_id),
                CONSTRAINT fk_holding_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                CONSTRAINT fk_holding_product FOREIGN KEY (product_id) REFERENCES wealth_products(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """,
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                tx_type VARCHAR(32) NOT NULL,
                amount DECIMAL(15, 2) NOT NULL,
                balance_after DECIMAL(15, 2) NOT NULL,
                counterparty_card VARCHAR(32) DEFAULT '',
                remark VARCHAR(255) DEFAULT '',
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT fk_tx_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """,
        ]
        with get_db_cursor() as cursor:
            for stmt in mysql_statements:
                cursor.execute(stmt)
        return

    # SQLite 表结构定义语句集合
    sqlite_statements: List[str] = [
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            card_number TEXT NOT NULL UNIQUE,
            username TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'customer',
            balance REAL NOT NULL DEFAULT 0.00,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            is_frozen INTEGER NOT NULL DEFAULT 0,
            phone TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS fixed_deposit_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            term_months INTEGER NOT NULL UNIQUE,
            annual_rate REAL NOT NULL,
            min_amount REAL NOT NULL DEFAULT 100.00,
            description TEXT DEFAULT '',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS fixed_deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            plan_id INTEGER NOT NULL,
            plan_name TEXT NOT NULL,
            principal REAL NOT NULL,
            term_months INTEGER NOT NULL,
            annual_rate REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'ACTIVE',
            start_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            maturity_date TEXT NOT NULL,
            redeemed_at TEXT NULL,
            interest_earned REAL NOT NULL DEFAULT 0.00,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS wealth_products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            risk_level TEXT NOT NULL,
            expected_return_rate REAL NOT NULL,
            min_purchase REAL NOT NULL DEFAULT 1000.00,
            lock_days INTEGER NOT NULL DEFAULT 0,
            description TEXT DEFAULT '',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS wealth_holdings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            amount REAL NOT NULL DEFAULT 0.00,
            accumulated_profit REAL NOT NULL DEFAULT 0.00,
            purchased_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (user_id, product_id),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY (product_id) REFERENCES wealth_products(id) ON DELETE CASCADE
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tx_type TEXT NOT NULL,
            amount REAL NOT NULL,
            balance_after REAL NOT NULL,
            counterparty_card TEXT DEFAULT '',
            remark TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """,
    ]
    with get_db_cursor() as cursor:
        for stmt in sqlite_statements:
            cursor.execute(stmt)
