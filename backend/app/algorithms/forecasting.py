# -*- coding: utf-8 -*-
"""
模块名称: forecasting.py
模块功能: 【选做要求1】基于账户历史余额时间序列数据的预测分析，采用
          “行为趋势（统计模型） + 确定性现金流（解析计算）” 分解模型：
          0. 剔除内部划转：买理财 / 存定期 / 赎回只是本人资金搬家，不计入收支趋势；
          1. 最小二乘线性回归（Ordinary Least Squares, OLS）：拟合长期收支线性趋势；
          2. Holt 阻尼趋势指数平滑（Damped Trend）：同时捕捉水平值与近期趋势斜率；
          3. 加权移动平均（Weighted Moving Average, WMA）：侧重近期余额波动平滑预测；
          4. 定期 / 理财的预期收益计提与定期到期回款按利率公式解析叠加。
          算法全部采用纯 Python 数值计算手写实现，便于教学演示与复杂度分析。
"""

import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Tuple


def _parse_datetime(raw_value: Any) -> datetime:
    """
    将数据库返回的时间字符串或 datetime 对象统一解析为 datetime 实例。

    Args:
        raw_value: 字符串或 datetime 格式的时间值。

    Returns:
        datetime: 标准化后的 datetime 对象。
    """
    if isinstance(raw_value, datetime):
        return raw_value
    text: str = str(raw_value).strip().replace("T", " ")
    # 截取前 19 位标准格式 YYYY-MM-DD HH:MM:SS
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return datetime.now()


def _aggregate_daily_balances(
    transactions: List[Dict[str, Any]],
    current_balance: float,
    max_history_days: int = 60,
) -> List[Tuple[str, float]]:
    """
    将账户交易流水按真实日历日聚合为等间隔的“每日日终余额”时间序列。

    关键修复：对无交易的中间日期执行“前向填充（Forward-Fill）”，
    保持每日余额为前一交易日日终余额，避免因仅保留有交易的稀疏日期
    而把“隔 30 天发生一次 4000 元支出”误判为“每天净流出 4000 元”。

    Args:
        transactions: 按时间升序排列的账户历史交易流水列表。
        current_balance: 账户当前实时活期余额（作为最新一日的兜底数据点）。
        max_history_days: 参与拟合的最大历史回溯天数，默认近 60 天。

    Returns:
        List[Tuple[str, float]]: 按真实日历连续排列的 (日期 YYYY-MM-DD, 日终余额) 列表。
    """
    # 使用字典记录每一天最后一笔交易后的余额快照
    daily_map: Dict[str, float] = {}
    for tx in transactions:
        tx_dt: datetime = _parse_datetime(tx["created_at"])
        day_str: str = tx_dt.strftime("%Y-%m-%d")
        daily_map[day_str] = float(tx["balance_after"])

    today_dt: datetime = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_str: str = today_dt.strftime("%Y-%m-%d")

    # 若尚无历史交易，则至少构造今天的一个数据点
    if not daily_map:
        return [(today_str, round(current_balance, 2))]

    # 确定历史序列起止日历日期（终点取最新交易日与今日的较晚者）
    sorted_days: List[str] = sorted(daily_map.keys())
    first_dt: datetime = datetime.strptime(sorted_days[0], "%Y-%m-%d")
    last_tx_dt: datetime = datetime.strptime(sorted_days[-1], "%Y-%m-%d")
    end_dt: datetime = max(last_tx_dt, today_dt)
    # 限制最长回溯窗口，防止超长历史稀释近期趋势
    min_start_dt: datetime = end_dt - timedelta(days=max_history_days - 1)
    start_dt: datetime = max(first_dt, min_start_dt)

    # 计算窗口起点之前的最近已知余额（用于前向填充初始值）
    running_balance: float = round(daily_map[sorted_days[0]], 2)
    start_str: str = start_dt.strftime("%Y-%m-%d")
    for day_key in sorted_days:
        if day_key <= start_str:
            running_balance = round(daily_map[day_key], 2)
        else:
            break

    # 逐日遍历连续日历，无交易日期沿用前一日日终余额（前向填充）
    continuous_series: List[Tuple[str, float]] = []
    cursor_dt: datetime = start_dt
    while cursor_dt <= end_dt:
        cur_str: str = cursor_dt.strftime("%Y-%m-%d")
        if cur_str in daily_map:
            running_balance = round(daily_map[cur_str], 2)
        elif cur_str == today_str:
            # 当日无交易时与账户当前实时余额保持一致
            running_balance = round(current_balance, 2)
        continuous_series.append((cur_str, running_balance))
        cursor_dt += timedelta(days=1)

    return continuous_series


def _fit_ols_linear_regression(y_values: List[float]) -> Tuple[float, float, float, float]:
    """
    最小二乘线性回归算法：拟合模型 y = slope * x + intercept。

    公式：
        slope = Σ((x_i - x̄)(y_i - ȳ)) / Σ((x_i - x̄)^2)
        intercept = ȳ - slope * x̄
    时间复杂度：O(n)，空间复杂度：O(1)。

    Args:
        y_values: 按时间顺序排列的历史余额数值列表。

    Returns:
        Tuple[float, float, float, float]: 四元组 (slope, intercept, r_squared, rmse)，
                                           分别表示斜率、截距、拟合优度 R² 和均方根误差 RMSE。
    """
    n: int = len(y_values)
    if n <= 1:
        base_val: float = y_values[0] if n == 1 else 0.0
        return 0.0, base_val, 1.0, 0.0

    # 构造等间隔时间索引 x = 0, 1, ..., n-1
    mean_x: float = (n - 1) / 2.0
    mean_y: float = sum(y_values) / n

    # 累加协方差分子与 x 方差分母
    numerator: float = 0.0
    denominator: float = 0.0
    for idx, y_val in enumerate(y_values):
        dx: float = idx - mean_x
        dy: float = y_val - mean_y
        numerator += dx * dy
        denominator += dx * dx

    # 计算回归斜率与截距
    slope: float = (numerator / denominator) if denominator != 0 else 0.0
    intercept: float = mean_y - slope * mean_x

    # 计算残差平方和 (SSE) 与总离差平方和 (SST) 以评估拟合质量
    sse: float = 0.0
    sst: float = 0.0
    for idx, y_val in enumerate(y_values):
        y_pred: float = slope * idx + intercept
        sse += (y_val - y_pred) ** 2
        sst += (y_val - mean_y) ** 2

    # 计算拟合优度 R² 与均方根误差 RMSE
    r_squared: float = 1.0 - (sse / sst) if sst > 1e-9 else 1.0
    rmse: float = math.sqrt(sse / n)
    return slope, intercept, round(max(0.0, min(1.0, r_squared)), 4), round(rmse, 2)


def _predict_holt_exponential_smoothing(
    y_values: List[float],
    horizon_days: int,
    alpha: float = 0.35,
    beta: float = 0.15,
    phi: float = 0.88,
) -> List[float]:
    """
    Holt 阻尼趋势双参数指数平滑预测算法（Gardner-McKenzie Damped Trend）。

    递推方程：
        L_t = α * y_t + (1 - α) * (L_{t-1} + φ * T_{t-1})
        T_t = β * (L_t - L_{t-1}) + (1 - β) * φ * T_{t-1}
        ŷ_{n+h} = L_n + (φ + φ² + ... + φ^h) * T_n
    引入阻尼系数 φ ∈ (0, 1) 可防止单笔大额转出/买理财在长周期外推中被线性放大至清零。

    Args:
        y_values: 按真实日历连续排列的历史日终余额序列。
        horizon_days: 向未来预测的天数。
        alpha: 水平平滑系数（0 < alpha < 1）。
        beta: 趋势平滑系数（0 < beta < 1）。
        phi: 趋势阻尼系数（0 < phi <= 1，默认 0.88）。

    Returns:
        List[float]: 未来 horizon_days 天的逐日预测余额列表（非负截断）。
    """
    n: int = len(y_values)
    if n == 0:
        return [0.0] * horizon_days
    if n == 1:
        return [round(max(0.0, y_values[0]), 2)] * horizon_days

    # 初始化水平值 L_0 与初始趋势值 T_0
    level: float = y_values[0]
    trend: float = y_values[1] - y_values[0]

    # 迭代更新每个历史时间步的水平与阻尼趋势估计
    for idx in range(1, n):
        prev_level: float = level
        level = alpha * y_values[idx] + (1.0 - alpha) * (level + phi * trend)
        trend = beta * (level - prev_level) + (1.0 - beta) * phi * trend

    # 推演未来 h 天的阻尼趋势预测值
    forecasts: List[float] = []
    damped_weight_sum: float = 0.0
    phi_power: float = 1.0
    for _ in range(1, horizon_days + 1):
        phi_power *= phi
        damped_weight_sum += phi_power
        predicted_val: float = max(0.0, level + damped_weight_sum * trend)
        forecasts.append(round(predicted_val, 2))
    return forecasts


def _predict_weighted_moving_average(
    y_values: List[float],
    horizon_days: int,
    window: int = 5,
) -> List[float]:
    """
    加权移动平均（WMA）滚动预测算法，近期数据赋予更高线性权重。

    Args:
        y_values: 历史余额序列。
        horizon_days: 预测未来天数。
        window: 滑动窗口大小，默认取最近 5 个数据点。

    Returns:
        List[float]: 未来 horizon_days 天的预测余额列表。
    """
    if not y_values:
        return [0.0] * horizon_days

    # 复制历史序列用于多步滚动预测
    series: List[float] = list(y_values)
    forecasts: List[float] = []

    for _ in range(horizon_days):
        # 截取当前滑动窗口内的最近数据
        actual_window: int = min(window, len(series))
        recent_slice: List[float] = series[-actual_window:]
        # 权重为 1, 2, ..., actual_window，越近期权重越大
        weight_sum: int = actual_window * (actual_window + 1) // 2
        weighted_sum: float = sum(
            val * (idx + 1) for idx, val in enumerate(recent_slice)
        )
        next_pred: float = round(max(0.0, weighted_sum / weight_sum), 2)
        forecasts.append(next_pred)
        series.append(next_pred)
    return forecasts


# 账户内部资金划转类交易：仅在本人活期 / 定期 / 理财之间搬家，不代表真实收入或消费
INTERNAL_TX_TYPES: Tuple[str, ...] = ("FIXED_IN", "FIXED_OUT", "WEALTH_BUY", "WEALTH_REDEEM")

# 预测口径名称映射
SCOPE_LABELS: Dict[str, str] = {
    "total": "总资产口径（活期 + 定期 + 理财）",
    "demand": "活期余额口径（可用资金）",
}


def _strip_internal_transfers(transactions: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], int]:
    """
    剔除内部资金划转，重建“外部收支行为余额”序列。

    做法：维护累计“已划出到定期/理财的资金” parked，
    行为余额 = 活期日终余额 + parked。这样买理财 / 存定期前后行为余额保持不变，
    模型只学习真实的工资入账、消费支出与转账行为。

    Args:
        transactions: 按时间升序排列的交易流水（需包含 tx_type、amount、balance_after）。

    Returns:
        Tuple[List[Dict[str, Any]], int]: (调整后的流水列表, 被识别为内部划转的交易笔数)。
    """
    # 累计划出到定期 / 理财的资金净额
    parked_amount: float = 0.0
    # 内部划转交易计数
    internal_count: int = 0
    adjusted: List[Dict[str, Any]] = []
    for tx in transactions:
        if tx.get("tx_type") in INTERNAL_TX_TYPES:
            # 买入时 amount 为负，划出资金增加；赎回时 amount 为正，划出资金减少
            parked_amount -= float(tx["amount"])
            internal_count += 1
        adjusted.append(
            {
                "created_at": tx["created_at"],
                "balance_after": float(tx["balance_after"]) + parked_amount,
            }
        )
    return adjusted, internal_count


def _model_increments(
    y_values: List[float],
    horizon_days: int,
    method: str,
    slope: float,
) -> List[float]:
    """
    计算所选模型相对“最后一个观测值”的未来增量序列 Δ_1 ... Δ_h。

    以增量形式输出（而非绝对值），可把统计模型学到的“行为趋势”
    叠加到任意口径（总资产 / 活期）的当前值上，同时避免 OLS 截距造成的首日跳变。

    Args:
        y_values: 行为余额历史序列。
        horizon_days: 预测天数。
        method: 模型名称 linear / holt / wma。
        slope: OLS 回归斜率（linear 模型直接使用）。

    Returns:
        List[float]: 长度为 horizon_days 的增量列表。
    """
    last_value: float = y_values[-1]
    if method == "holt":
        raw: List[float] = _predict_holt_exponential_smoothing(y_values, horizon_days)
    elif method == "wma":
        raw = _predict_weighted_moving_average(y_values, horizon_days)
    else:
        return [slope * step for step in range(1, horizon_days + 1)]
    return [value - last_value for value in raw]


def _project_positions(
    positions: List[Dict[str, Any]],
    start_date: datetime,
    horizon_days: int,
) -> Tuple[List[float], List[float], List[Dict[str, Any]]]:
    """
    解析计算已持有定期 / 理财在预测期内的确定性现金流。

    - 收益计提（计入总资产）：本金 × 年化利率 × 天数 / 365；
    - 定期到期回款（计入活期）：到期日当天本金 + 整期利息转回活期。

    Args:
        positions: 持仓列表，每项含 kind(fixed/wealth)、name、principal、annual_rate，
                   定期另含 maturity_date 与 term_months。
        start_date: 预测起点日期（历史序列最后一天）。
        horizon_days: 预测天数。

    Returns:
        Tuple: (逐日累计收益计提列表, 逐日累计到期回款列表, 到期事件明细列表)。
    """
    accrual: List[float] = [0.0] * horizon_days
    maturity_inflow: List[float] = [0.0] * horizon_days
    events: List[Dict[str, Any]] = []
    for pos in positions:
        principal: float = float(pos["principal"])
        daily_yield: float = principal * float(pos["annual_rate"]) / 365.0
        maturity_step: int = horizon_days + 1
        if pos.get("kind") == "fixed" and pos.get("maturity_date"):
            maturity_dt: datetime = _parse_datetime(pos["maturity_date"]).replace(hour=0, minute=0, second=0)
            maturity_step = (maturity_dt - start_date).days
        for step in range(1, horizon_days + 1):
            # 到期后不再继续计提（资金已回到活期）
            accrual[step - 1] += daily_yield * min(step, max(maturity_step, 0))
        if 1 <= maturity_step <= horizon_days:
            # 到期回款 = 本金 + 整期定期利息
            payout: float = principal * (1 + float(pos["annual_rate"]) * int(pos.get("term_months", 0)) / 12)
            for step in range(maturity_step, horizon_days + 1):
                maturity_inflow[step - 1] += payout
            events.append(
                {
                    "date": (start_date + timedelta(days=maturity_step)).strftime("%Y-%m-%d"),
                    "name": pos.get("name", "定期存单"),
                    "amount": round(payout, 2),
                }
            )
    return accrual, maturity_inflow, events


def forecast_account_balance(
    transactions: List[Dict[str, Any]],
    current_balance: float,
    horizon_days: int = 14,
    method: str = "linear",
    scope: str = "demand",
    positions: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    """
    账户余额预测分析主入口（“行为趋势 + 确定性现金流”分解模型）。

    预测值 = 当前值 + 行为趋势增量（统计模型） + 已知现金流（解析计算）

    1. 剔除内部划转：买理财 / 存定期只是资金搬家，不计入收支趋势；
    2. 行为趋势：在剔除后的序列上运行 OLS / Holt 阻尼平滑 / WMA；
    3. 已知现金流：总资产口径叠加定期与理财的预期收益计提；
       活期口径叠加预测期内到期的定期回款；
    4. 置信区间：按历史日变动标准差 σ，以随机游走 1.96·σ·√h 发散。

    Args:
        transactions: 历史交易流水（按时间升序，需含 tx_type、amount、balance_after）。
        current_balance: 当前活期余额。
        horizon_days: 预测天数（3 ~ 60）。
        method: 模型名称 linear / holt / wma。
        scope: 预测口径 total（总资产）/ demand（活期余额）。
        positions: 当前持有的定期 / 理财持仓列表（见 _project_positions）。

    Returns:
        Dict[str, Any]: 预测报告（历史序列、预测序列、评估指标、口径说明与建议）。
    """
    safe_horizon: int = max(3, min(60, horizon_days))
    scope = scope if scope in SCOPE_LABELS else "demand"
    positions = positions or []
    invested_principal: float = round(sum(float(p["principal"]) for p in positions), 2)
    floating_profit: float = round(sum(float(p.get("current_profit", 0.0)) for p in positions), 2)

    # 1. 活期原始序列与剔除内部划转后的行为序列（两者日期对齐）
    demand_series: List[Tuple[str, float]] = _aggregate_daily_balances(transactions, current_balance)
    adjusted_tx, internal_count = _strip_internal_transfers(transactions)
    parked_now: float = (adjusted_tx[-1]["balance_after"] - float(transactions[-1]["balance_after"])) if transactions else 0.0
    behaviour_series: List[Tuple[str, float]] = _aggregate_daily_balances(adjusted_tx, current_balance + parked_now)
    behaviour_values: List[float] = [value for _, value in behaviour_series]
    n_points: int = len(behaviour_values)

    # 2. 在行为序列上拟合趋势与评估指标
    slope, _intercept, r_squared, rmse = _fit_ols_linear_regression(behaviour_values)
    daily_changes: List[float] = [behaviour_values[i] - behaviour_values[i - 1] for i in range(1, n_points)]
    is_flat: bool = all(abs(change) < 0.005 for change in daily_changes)
    # 序列无波动时 R² 分母为 0，数学上无定义，返回 None 由前端显示“—”
    r_squared_out: float | None = None if is_flat else r_squared

    if method not in ("linear", "holt", "wma"):
        method = "linear"
    method_label: str = {
        "linear": "最小二乘线性回归 (OLS)",
        "holt": "Holt 阻尼趋势指数平滑",
        "wma": "加权移动平均 (WMA)",
    }[method]
    increments: List[float] = _model_increments(behaviour_values, safe_horizon, method, slope)

    # 3. 确定性现金流
    last_date: datetime = datetime.strptime(behaviour_series[-1][0], "%Y-%m-%d")
    accrual, maturity_inflow, maturity_events = _project_positions(positions, last_date, safe_horizon)

    # 4. 根据口径组装当前值、历史序列与预测值
    if scope == "total":
        # 总资产 = 活期余额 + 定期/理财本金 + 理财实时浮动盈亏（与账户总览完全一致）
        current_value: float = round(current_balance + invested_principal + floating_profit, 2)
        # 历史行为序列整体平移，使末端与当前总资产对齐
        shift: float = current_value - behaviour_values[-1]
        history_points: List[Dict[str, Any]] = [
            {"date": d, "balance": round(v + shift, 2)} for d, v in behaviour_series
        ]
        predicted_values: List[float] = [
            round(max(0.0, current_value + increments[i] + accrual[i]), 2) for i in range(safe_horizon)
        ]
    else:
        current_value = round(current_balance, 2)
        history_points = [{"date": d, "balance": v} for d, v in demand_series]
        predicted_values = [
            round(max(0.0, current_value + increments[i] + maturity_inflow[i]), 2) for i in range(safe_horizon)
        ]

    # 5. 置信区间：σ 取历史日变动标准差与回归残差的较大者；无波动时给极小先验不确定度
    if len(daily_changes) >= 2:
        mean_change: float = sum(daily_changes) / len(daily_changes)
        change_std: float = math.sqrt(sum((c - mean_change) ** 2 for c in daily_changes) / (len(daily_changes) - 1))
    else:
        change_std = 0.0
    sigma: float = max(change_std, rmse / max(math.sqrt(n_points), 1.0))
    if sigma < 1.0:
        sigma = max(current_value * 0.0005, 1.0)
    forecast_points: List[Dict[str, Any]] = []
    for step in range(1, safe_horizon + 1):
        pred_val: float = predicted_values[step - 1]
        margin: float = 1.96 * sigma * math.sqrt(step)
        forecast_points.append(
            {
                "date": (last_date + timedelta(days=step)).strftime("%Y-%m-%d"),
                "predicted_balance": pred_val,
                "lower_bound": round(max(0.0, pred_val - margin), 2),
                "upper_bound": round(pred_val + margin, 2),
            }
        )

    # 6. 趋势研判与建议
    end_predicted: float = predicted_values[-1]
    delta_amount: float = round(end_predicted - current_value, 2)
    daily_yield_total: float = round(accrual[0], 2) if accrual else 0.0
    low_confidence: bool = n_points < 7
    if slope > 15.0:
        trend_status: str = "UPWARD"
        trend_text: str = f"剔除内部划转后，真实收支呈净流入趋势（日均约 ¥{slope:,.2f}）"
    elif slope < -15.0:
        trend_status = "DOWNWARD"
        trend_text = f"剔除内部划转后，真实收支呈净流出趋势（日均约 ¥{slope:,.2f}）"
    else:
        trend_status = "STABLE"
        trend_text = f"剔除内部划转后，真实收支基本平稳（日均 ¥{slope:,.2f}）"

    advice_parts: List[str] = [trend_text]
    if internal_count:
        advice_parts.append(f"已识别 {internal_count} 笔买理财 / 存定期等内部划转，未计入收支趋势")
    if scope == "total" and invested_principal > 0:
        advice_parts.append(
            f"已持有定期与理财本金 ¥{invested_principal:,.2f}，按预期年化收益每日约增值 ¥{daily_yield_total:,.2f}"
        )
    if scope == "demand" and maturity_events:
        advice_parts.append(
            "预测期内有定期到期回款：" + "；".join(f"{e['date']} {e['name']} ¥{e['amount']:,.2f}" for e in maturity_events)
        )
    advice_parts.append(f"预计 {safe_horizon} 天后{'总资产' if scope == 'total' else '活期余额'}约 ¥{end_predicted:,.2f}")
    if low_confidence:
        advice_parts.append(f"历史数据仅 {n_points} 天，趋势可信度较低，积累更多交易后预测会更准确")
    advice: str = "；".join(advice_parts) + "。"

    return {
        "method": method,
        "method_label": method_label,
        "scope": scope,
        "scope_label": SCOPE_LABELS[scope],
        "horizon_days": safe_horizon,
        "current_balance": current_value,
        "predicted_end_balance": end_predicted,
        "predicted_change": delta_amount,
        "daily_slope": round(slope, 2),
        "r_squared": r_squared_out,
        "rmse": rmse,
        "sigma": round(sigma, 2),
        "trend_status": trend_status,
        "advice": advice,
        "data_points": n_points,
        "low_confidence": low_confidence,
        "excluded_internal_count": internal_count,
        "invested_principal": invested_principal,
        "daily_expected_yield": daily_yield_total,
        "maturity_events": maturity_events,
        "history": history_points,
        "forecast": forecast_points,
    }
