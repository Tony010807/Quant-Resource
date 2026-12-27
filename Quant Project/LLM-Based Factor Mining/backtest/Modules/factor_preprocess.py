"""按行情日历筛选有效截面、缩尾、中性化及标准化。"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .utils.factor_basic import time_duration
from .factor_data import InsufficientData, NORMAL, UP, DOWN, UNKNOWN


METHODS = ("size_industry", "size", "industry", "none")


def select_quotes(quotes, *, start_date=None, end_date=None, duration=None):
    """根据起止日期或回测时长截取行情，指定区间没有交易日时抛出异常。"""
    if start_date is None and end_date is None and duration is None:
        return quotes
    ####### 按指定起止日期或回测时长截取行情
    selected = time_duration(quotes, duration=duration, start_date=start_date, end_date=end_date)
    if selected.empty:
        raise InsufficientData("指定时间区间内没有交易日")
    return selected


@dataclass(frozen=True)
class Exposures:
    state: pd.DataFrame
    valid: pd.DataFrame
    log_cap: pd.DataFrame | None
    industry: pd.DataFrame | None


def prepare_exposures(quotes, market_cap=None, industry=None, method="size_industry", *, state):
    """每个进程只对齐一次公共矩阵。缺少的行业编码为 -1，0 是有效行业。"""
    if method not in METHODS:
        raise ValueError(f"不支持的中性化模式 {method}")
    state = state.reindex(index=quotes.index, columns=quotes.columns, fill_value=UNKNOWN)
    # T 日保留涨跌停股票，剔除停牌和未知状态。买卖限制按 T+1 日收盘状态执行。
    valid = np.isfinite(quotes) & quotes.gt(0) & state.isin([NORMAL, UP, DOWN])
    log_cap = groups = None
    if method in ("size", "size_industry"):
        if market_cap is None:
            raise ValueError("市值中性化需要流通市值")
        cap = market_cap.reindex_like(quotes)
        ####### 市值中性化筛选：仅保留流通市值有限且为正的股票
        good = np.isfinite(cap) & cap.gt(0)
        valid &= good
        log_cap = np.log(cap.where(good))
    if method in ("industry", "size_industry"):
        if industry is None:
            raise ValueError("行业中性化需要申万一级行业")
        groups = industry.reindex(index=quotes.index, columns=quotes.columns, fill_value=-1)
        ####### 行业中性化筛选：剔除缺失行业，保留编码为 0 的有效行业
        valid &= groups.ge(0)
    if not valid.to_numpy().any():
        raise InsufficientData("所选区间内没有正常交易行情与所需中性化数据的有效交集")
    return Exposures(state, valid, log_cap, groups)


def align_and_filter(values, valid):
    """将因子对齐到行情日期和股票代码，把无效样本及非有限因子值设为空。"""
    ####### 按行情日期和股票代码对齐因子宽表
    signal = values.unstack().reindex_like(valid)
    ####### 合并基础数据筛选条件与因子有效性检查，只将不合格的当日因子值置空
    return signal.where(valid & np.isfinite(signal))


def winsorize(values):
    """将截面两端的极值分别限制在第 1 和第 99 百分位。"""
    low, high = np.quantile(values, [0.01, 0.99])
    return np.clip(values, low, high)


def neutralize(y, log_cap=None, industry=None):
    """输入为单日有效样本。按传入的暴露做等权回归，均为空时跳过。"""
    if industry is None and log_cap is None:
        return y
    if industry is None:
        def demean(v):
            """从每个样本值中减去当日全截面均值。"""
            return v - v.mean()
        rank = 1
    else:
        counts = np.bincount(industry)
        rank = np.count_nonzero(counts)

        def demean(v):
            """按行业计算当日均值，并从各股票的样本值中减去所属行业均值。"""
            sums = np.bincount(industry, weights=v)
            return v - sums[industry] / counts[industry]

    ####### 样本数量不足以完成中性化时跳过当天截面
    if y.size <= rank + int(log_cap is not None):
        return None
    residual = demean(y)
    if log_cap is not None:
        # 同时对因子和对数市值做行业内去均值，等价于行业哑变量与市值联合回归。
        x = demean(log_cap)
        # 一维点积用逐元素乘积求和，避免 macOS Accelerate 的浮点异常误报。
        xx = np.sum(x * x)
        ####### 去均值后的对数市值几乎没有变化时跳过当天截面
        if xx <= np.finfo(float).eps * np.sum(log_cap * log_cap):
            return None
        residual -= x * (np.sum(x * residual) / xx)
    return residual


def standardize(residual, scale):
    """将残差转换为截面标准分数，残差缺失或标准差无效、过小时返回 None。"""
    if residual is None:
        return None
    std = residual.std(ddof=0)
    ####### 残差标准差无效或过小时跳过当天截面
    if not np.isfinite(std) or std <= 1e-12 * scale:
        return None
    return (residual - residual.mean()) / std


def prepare_signal(values, quotes, exposures):
    """按日处理有效股票，保持报价不变。组合和 IC 延用各自的时间范围。"""
    signal = align_and_filter(values, exposures.valid)
    data = signal.to_numpy(dtype=float, copy=True)
    caps = exposures.log_cap.to_numpy() if exposures.log_cap is not None else None
    groups = exposures.industry.to_numpy() if exposures.industry is not None else None
    for i, row in enumerate(data):
        ####### 只对当日通过筛选的股票做缩尾、中性化和标准化
        mask = np.isfinite(row)
        if not mask.any():
            continue
        y = winsorize(row[mask])
        residual = neutralize(y, None if caps is None else caps[i, mask],
                             None if groups is None else groups[i, mask])
        z = standardize(residual, np.abs(y).max())
        row[mask] = np.nan if z is None else z
    ####### 按首末有效信号日裁剪组合区间，保留末次信号后的成交日和首个收益日（如有）
    signal = time_duration(pd.DataFrame(data, index=quotes.index, columns=quotes.columns), duration="signal")
    if signal.empty:
        raise InsufficientData("预处理后没有有效截面，请检查样本数量、数据交集和回归暴露")
    return signal, quotes.loc[signal.index], quotes
