-- ============================================================
-- 文件名称: init.sql
-- 功能描述: 网上银行仿真系统 MySQL 8.0 初始化建表脚本
-- 字符集:   utf8mb4（支持完整中文与特殊符号）
-- ============================================================

CREATE DATABASE IF NOT EXISTS online_bank_db
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE online_bank_db;

-- 1. 用户表（包含管理员与储户两个角色）
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '用户主键ID',
    card_number VARCHAR(32) NOT NULL UNIQUE COMMENT '银行卡号/管理员账号（唯一索引）',
    username VARCHAR(64) NOT NULL COMMENT '用户真实姓名',
    password_hash VARCHAR(255) NOT NULL COMMENT 'bcrypt 加盐哈希后的密码',
    role VARCHAR(16) NOT NULL DEFAULT 'customer' COMMENT '角色类型: admin(管理员) / customer(储户)',
    balance DECIMAL(15, 2) NOT NULL DEFAULT 0.00 COMMENT '活期账户余额（元）',
    failed_attempts INT NOT NULL DEFAULT 0 COMMENT '连续密码输入错误次数',
    is_frozen TINYINT(1) NOT NULL DEFAULT 0 COMMENT '账号冻结标志: 0-正常, 1-已冻结',
    phone VARCHAR(32) DEFAULT '' COMMENT '预留手机号',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '开户时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后更新时间',
    INDEX idx_users_role (role),
    INDEX idx_users_frozen (is_frozen)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='银行用户信息表';

-- 2. 定期存款方案表（半年、一年、三年、五年期等）
CREATE TABLE IF NOT EXISTS fixed_deposit_plans (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '定期方案主键ID',
    name VARCHAR(64) NOT NULL COMMENT '定期产品名称（如半年期定期存款）',
    term_months INT NOT NULL UNIQUE COMMENT '存期（单位：月，如6/12/36/60）',
    annual_rate DECIMAL(6, 4) NOT NULL COMMENT '年化利率（小数形式，如0.0185表示1.85%）',
    min_amount DECIMAL(15, 2) NOT NULL DEFAULT 100.00 COMMENT '最低起存金额（元）',
    description VARCHAR(255) DEFAULT '' COMMENT '产品说明',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否上架: 1-上架, 0-下架',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='定期存款利率方案表';

-- 3. 储户定期存单表（记录每笔活期转定期的存单）
CREATE TABLE IF NOT EXISTS fixed_deposits (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '定期存单主键ID',
    user_id INT NOT NULL COMMENT '所属储户ID',
    plan_id INT NOT NULL COMMENT '关联定期方案ID',
    plan_name VARCHAR(64) NOT NULL COMMENT '定期方案名称快照',
    principal DECIMAL(15, 2) NOT NULL COMMENT '存入本金（元）',
    term_months INT NOT NULL COMMENT '存期（月）',
    annual_rate DECIMAL(6, 4) NOT NULL COMMENT '存入时锁定年化利率',
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE' COMMENT '状态: ACTIVE(持有中) / REDEEMED(已转活期)',
    start_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '起息日期',
    maturity_date DATETIME NOT NULL COMMENT '到期日期',
    redeemed_at DATETIME NULL COMMENT '转回活期时间',
    interest_earned DECIMAL(15, 2) NOT NULL DEFAULT 0.00 COMMENT '实际结算利息（元）',
    INDEX idx_fixed_user_status (user_id, status),
    CONSTRAINT fk_fixed_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='储户定期存单表';

-- 4. 理财产品目录表（区分保本收益、低风险、中风险、高风险）
CREATE TABLE IF NOT EXISTS wealth_products (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '理财产品主键ID',
    code VARCHAR(32) NOT NULL UNIQUE COMMENT '理财产品编码',
    name VARCHAR(100) NOT NULL COMMENT '理财产品名称',
    risk_level VARCHAR(32) NOT NULL COMMENT '风险等级: PRINCIPAL_PROTECTED/LOW/MEDIUM/HIGH',
    expected_return_rate DECIMAL(6, 4) NOT NULL COMMENT '预期年化收益率（小数形式）',
    min_purchase DECIMAL(15, 2) NOT NULL DEFAULT 1000.00 COMMENT '起购金额（元）',
    lock_days INT NOT NULL DEFAULT 0 COMMENT '建议持有天数（0表示随时可转出）',
    description VARCHAR(500) DEFAULT '' COMMENT '产品特点与风险提示',
    is_active TINYINT(1) NOT NULL DEFAULT 1 COMMENT '在售状态: 1-在售, 0-停售',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '上架时间',
    INDEX idx_wealth_risk (risk_level)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='理财产品信息表';

-- 5. 储户理财持仓表
CREATE TABLE IF NOT EXISTS wealth_holdings (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '理财持仓主键ID',
    user_id INT NOT NULL COMMENT '所属储户ID',
    product_id INT NOT NULL COMMENT '理财产品ID',
    amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00 COMMENT '当前持有本金（元）',
    accumulated_profit DECIMAL(15, 2) NOT NULL DEFAULT 0.00 COMMENT '累计已结算收益（元）',
    purchased_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '首次购买时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '最后变动时间',
    UNIQUE KEY uk_user_product (user_id, product_id),
    CONSTRAINT fk_holding_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_holding_product FOREIGN KEY (product_id) REFERENCES wealth_products(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='储户理财持仓表';

-- 6. 账户交易历史记录表（同时作为余额预测分析的历史时间序列数据源）
CREATE TABLE IF NOT EXISTS transactions (
    id INT AUTO_INCREMENT PRIMARY KEY COMMENT '交易流水主键ID',
    user_id INT NOT NULL COMMENT '所属用户ID',
    tx_type VARCHAR(32) NOT NULL COMMENT '交易类型: DEPOSIT/TRANSFER_OUT/TRANSFER_IN/FIXED_IN/FIXED_OUT/WEALTH_BUY/WEALTH_REDEEM/PASSWORD_CHANGE',
    amount DECIMAL(15, 2) NOT NULL COMMENT '本次变动金额（正数表示流入，负数表示流出）',
    balance_after DECIMAL(15, 2) NOT NULL COMMENT '交易完成后的活期余额快照（元）',
    counterparty_card VARCHAR(32) DEFAULT '' COMMENT '对方卡号或关联产品编码',
    remark VARCHAR(255) DEFAULT '' COMMENT '交易摘要说明',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '交易发生时间',
    INDEX idx_tx_user_time (user_id, created_at),
    CONSTRAINT fk_tx_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='账户交易历史流水表';
