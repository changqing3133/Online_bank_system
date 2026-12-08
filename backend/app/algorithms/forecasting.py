# -*- coding: utf-8 -*-
"""
模块名称: forecasting.py
模块功能: 【选做要求1】基于账户历史余额时间序列数据，实现多种数值预测算法：
          1. 最小二乘线性回归（Ordinary Least Squares, OLS）：拟合长期收支线性趋势；
          2. Holt 双参数指数平滑法（Double Exponential Smoothing）：同时捕捉水平值与近期趋势斜率；
          3. 加权移动平均（Weighted Moving Average, WMA）：侧重近期余额波动平滑预测。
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


def forecast_account_balance(
    transactions: List[Dict[str, Any]],
    current_balance: float,
    horizon_days: int = 14,
    method: str = "linear",
) -> Dict[str, Any]:
    """
    账户历史余额预测分析主入口函数。

    根据用户历史交易流水聚合日终余额，运行指定的预测模型（默认最小二乘线性回归，
    亦支持 Holt 指数平滑与加权移动平均），输出历史序列、未来预测序列、
    95% 近似置信区间以及趋势分析建议。

    Args:
        transactions: 账户历史交易流水列表（按时间升序）。
        current_balance: 账户当前实时活期余额。
        horizon_days: 预测未来天数（范围 3 ~ 60 天，默认 14 天）。
        method: 预测算法名称："linear"（线性回归）、"holt"（Holt指数平滑）、"wma"（加权移动平均）。

    Returns:
        Dict[str, Any]: 包含历史点、预测点、模型评估指标与文字洞察的完整分析报告字典。
    """
    # 限制预测天数在合理范围内
    safe_horizon: int = max(3, min(60, horizon_days))

    # 1. 聚合每日日终余额时间序列
    daily_series: List[Tuple[str, float]] = _aggregate_daily_balances(
        transactions, current_balance
    )
    history_dates: List[str] = [item[0] for item in daily_series]
    history_balances: List[float] = [item[1] for item in daily_series]

    # 2. 始终计算最小二乘线性回归参数，用于输出趋势斜率、R² 与误差带
    slope, intercept, r_squared, rmse = _fit_ols_linear_regression(history_balances)

    # 3. 根据所选算法生成未来预测值序列
    n_points: int = len(history_balances)
    if method == "holt":
        method_label: str = "Holt 双参数指数平滑法"
        predicted_values: List[float] = _predict_holt_exponential_smoothing(
            history_balances, safe_horizon
        )
    elif method == "wma":
        method_label = "加权移动平均法 (WMA)"
        predicted_values = _predict_weighted_moving_average(
            history_balances, safe_horizon
        )
    else:
        method = "linear"
        method_label = "最小二乘线性回归 (OLS)"
        predicted_values = [
            round(max(0.0, slope * (n_points - 1 + step) + intercept), 2)
            for step in range(1, safe_horizon + 1)
        ]

    # 4. 生成未来预测日期及 95% 近似置信区间（随预测步长略微发散）
    last_date: datetime = datetime.strptime(history_dates[-1], "%Y-%m-%d")
    forecast_points: List[Dict[str, Any]] = []
    # 基础不确定度，防止单点或完全线性时带宽为 0
    base_sigma: float = max(rmse, current_balance * 0.015, 50.0)

    for step in range(1, safe_horizon + 1):
        future_date_str: str = (last_date + timedelta(days=step)).strftime("%Y-%m-%d")
        pred_val: float = predicted_values[step - 1]
        margin: float = round(1.96 * base_sigma * math.sqrt(1.0 + step / max(n_points, 5)) * 0.35, 2)
        forecast_points.append(
            {
                "date": future_date_str,
                "predicted_balance": pred_val,
                "lower_bound": round(max(0.0, pred_val - margin), 2),
                "upper_bound": round(pred_val + margin, 2),
            }
        )

    # 5. 生成趋势研判与理财建议文案
    end_predicted: float = predicted_values[-1]
    delta_amount: float = round(end_predicted - current_balance, 2)
    if slope > 15.0:
        trend_status: str = "UPWARD"
        advice: str = (
            f"账户历史余额呈稳健上升趋势（日均净增长约 ¥{slope:.2f}），"
            f"预计 {safe_horizon} 天后余额可达 ¥{end_predicted:,.2f}，建议将部分闲置活期资金配置为定期存款或低风险理财以提升收益。"
        )
    elif slope < -15.0:
        trend_status = "DOWNWARD"
        advice = (
            f"账户历史余额呈持续消耗趋势（日均净变化约 ¥{slope:.2f}），"
            f"预计 {safe_horizon} 天后余额约为 ¥{end_predicted:,.2f}，建议合理控制大额支出并保留充足活期备付金。"
        )
    else:
        trend_status = "STABLE"
        advice = (
            f"账户余额走势整体平稳（日均波动 ¥{slope:.2f}），"
            f"预计 {safe_horizon} 天后余额维持在 ¥{end_predicted:,.2f} 左右，可按需搭配半年期定期或保本收益类产品。"
        )

    return {
        "method": method,
        "method_label": method_label,
        "horizon_days": safe_horizon,
        "current_balance": round(current_balance, 2),
        "predicted_end_balance": end_predicted,
        "predicted_change": delta_amount,
        "daily_slope": round(slope, 2),
        "r_squared": r_squared,
        "rmse": rmse,
        "trend_status": trend_status,
        "advice": advice,
        "history": [
            {"date": d, "balance": b} for d, b in daily_series
        ],
        "forecast": forecast_points,
    }
