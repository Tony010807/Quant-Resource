"""因子 IC 分析统一入口。signal 已按交易日和股票对齐，prices 可含信号期后的行情。"""
import numpy as np
import pandas as pd


def _cross_section_corr(signal, forward_returns, method="spearman"):
    """逐日使用两个矩阵共同有效的股票计算截面相关性。"""
    if method not in ("spearman", "pearson"):
        raise ValueError("method 必须为 spearman 或 pearson")
    # 按日期分块，限制多进程回测中排名和中心化矩阵的峰值内存。
    if len(signal) > 128:
        return pd.concat([
            _cross_section_corr(signal.iloc[i:i+128], forward_returns.iloc[i:i+128], method)
            for i in range(0, len(signal), 128)
        ])
    ####### 截面配对筛选：仅保留两侧数据均非空的股票
    valid = signal.notna() & forward_returns.notna()
    scores = signal.where(valid)
    returns = forward_returns.where(valid)
    if method == "spearman":
        scores = scores.rank(axis=1)
        returns = returns.rank(axis=1)
    else:
        # 浮点均值的舍入误差可能使常数截面出现极小的非零方差。
        varying = scores.max(axis=1).gt(scores.min(axis=1)) & returns.max(axis=1).gt(returns.min(axis=1))
    x = scores.sub(scores.mean(axis=1), axis=0)
    y = returns.sub(returns.mean(axis=1), axis=0)
    numerator = (x * y).sum(axis=1)
    denominator = np.sqrt(x.pow(2).sum(axis=1) * y.pow(2).sum(axis=1))
    if method == "pearson":
        denominator = denominator.where(varying)
    return numerator.div(denominator.where(denominator.gt(0))).clip(-1, 1)


def IC(signal, prices, method="spearman", lag=1, *, position_time=1):
    """按信号日滚动配对 T+lag 至 T+lag+position_time 的累计收益。"""
    if isinstance(position_time, bool) or not isinstance(position_time, (int, np.integer)) or position_time < 1:
        raise ValueError("position_time 必须为正整数")
    if lag < 1:
        raise ValueError("lag 必须为正整数")
    method = method.lower()
    ####### IC 通用计算：主 IC 用 T 日因子匹配从 T+1 收盘起持有 position_time 个交易日的累计收益
    forward_returns = prices.shift(-lag - position_time).div(prices.shift(-lag)).sub(1)
    forward_returns = forward_returns.reindex_like(signal)
    name = "Spearman_IC" if method == "spearman" else "Pearson_IC"
    return _cross_section_corr(signal, forward_returns, method).rename(name)


def IC_mean(daily_ic, *, window_size=None):
    """计算日度 IC 均值，支持滚动窗口。"""
    if window_size is not None:
        return daily_ic.rolling(window_size).mean()
    return daily_ic.mean()


def IC_std(daily_ic, *, window_size=None):
    """计算日度 IC 样本标准差，支持滚动窗口。"""
    if window_size is not None:
        return daily_ic.rolling(window_size).std()
    return daily_ic.std()


def IC_IR(daily_ic, *, window_size=None):
    """日度 IC 均值除以样本标准差，标准差无效或为零时留空。"""
    mean = IC_mean(daily_ic, window_size=window_size)
    std = IC_std(daily_ic, window_size=window_size)
    if np.isscalar(std):
        return mean / std if std > 0 else np.nan
    return mean.div(std.where(std.gt(0)))


def IC_cumsum(daily_ic):
    """按时间累计日度 IC，缺失日保留为空。"""
    return daily_ic.cumsum()


def IC_ratio(daily_ic, threshold=0, absolute=False):
    """超过阈值的有效日比例，按列排除缺失值。"""
    values = daily_ic.abs() if absolute else daily_ic
    return values.gt(threshold).where(values.notna()).mean()


def IC_distribution(daily_ic):
    """日度 IC 的偏度和超额峰度。"""
    return {"skewness": daily_ic.skew(), "kurtosis": daily_ic.kurt()}


def autocorr_factor(signal, lag=1, method="spearman"):
    """在完整交易日历上比较相隔 lag 个交易日的因子截面。"""
    if lag < 1:
        raise ValueError("lag 必须为正整数")
    return _cross_section_corr(signal, signal.shift(lag), method.lower())


def IC_half_life(signal, prices, lag_period=20, method="spearman", *, first_ic=None):
    """在各滞后期共同有效的信号日计算均值。返回距首期的天数及衰减曲线。"""
    if lag_period < 2:
        raise ValueError("lag_period 至少为 2")
    if first_ic is None:
        first_ic = IC(signal, prices, method)
    series = {1: first_ic}
    for lag in range(2, lag_period + 1):
        series[lag] = IC(signal, prices, method, lag)
    ####### 计算单日 IC 衰减时只使用各期共同有效的信号日
    decay = IC_mean(pd.DataFrame(series).dropna())
    decay.index.name = "lag"
    hits = decay.abs().lt(abs(decay.iloc[0]) / 2)
    half_life = int(hits.idxmax() - 1) if hits.any() else np.nan
    return half_life, decay


def IC_analysis(signal, prices, methods=("spearman",), threshold=0.02,
                autocorr_lags=(1, 5, 20), lag_period=20, calculate_half_life=False,
                *, position_time=1):
    """仅计算已启用的方法。常规指标和累计曲线复用同一份日度 IC。"""
    if isinstance(methods, str):
        methods = (methods,)
    methods = tuple(dict.fromkeys(m.lower() for m in methods))
    if not methods or not set(methods) <= {"spearman", "pearson"}:
        raise ValueError("请选择 spearman 或 pearson")
    if not np.isfinite(threshold) or not 0 <= threshold <= 1:
        raise ValueError("IC 绝对值阈值必须在 0 至 1 之间")
    horizon = max(position_time, lag_period) if calculate_half_life else position_time
    # 为持有期收益和单日衰减保留足够行情，不改变持仓回测的起止日。
    start = prices.index.get_loc(signal.index[0])
    stop = prices.index.get_loc(signal.index[-1]) + horizon + 2
    prices = prices.iloc[start:stop]
    daily = pd.concat([IC(signal, prices, m, position_time=position_time) for m in methods], axis=1)
    cutoff = format(threshold, "g").replace(".", "")
    stats = {
        "ic_mean": IC_mean(daily),
        "ic_std": IC_std(daily),
        "icir": IC_IR(daily),
        "ic_positive_ratio": IC_ratio(daily),
        f"ic_abs_gt_{cutoff}": IC_ratio(daily, threshold, absolute=True),
        **{f"ic_{k}": v for k, v in IC_distribution(daily).items()},
        "ic_days": daily.count(),
    }
    summary, autocorr, decay, half_life = {}, {}, {}, {}
    for method, column in zip(methods, daily):
        for metric, values in stats.items():
            summary[f"{method}_{metric}"] = values[column]
        for lag in autocorr_lags:
            key = f"{method}_autocorr_{lag}d"
            autocorr[key] = autocorr_factor(signal, lag, method)
            summary[key] = autocorr[key].mean()
        if calculate_half_life:
            half_life[column], decay[column] = IC_half_life(
                signal, prices, lag_period, method, first_ic=daily[column] if position_time == 1 else None,
            )
            summary[f"{method}_ic_half_life"] = half_life[column]
    return {
        "position_time": position_time, "daily_ic": daily, "cumulative_ic": IC_cumsum(daily), "summary": summary,
        "autocorr": pd.DataFrame(autocorr, index=signal.index),
        "ic_decay": pd.DataFrame(decay), "half_life": half_life,
    }
