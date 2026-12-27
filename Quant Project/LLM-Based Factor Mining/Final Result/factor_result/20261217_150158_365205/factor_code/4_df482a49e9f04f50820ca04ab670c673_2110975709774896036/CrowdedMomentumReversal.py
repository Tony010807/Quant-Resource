# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：收益按复权价计算。
# 假设/待确认：历史不足min_periods时保留缺失。
# 假设/待确认：换手率分位含当日，并列取平均秩。

import pandas as pd


def _to_datetime_safe(series):
    """安全转换日期列，兼容 datetime、YYYYMMDD 字符串/整数及常见日期字符串。"""
    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(series)

    s = series.copy()
    s_str = s.astype(str).str.strip()
    s_str = s_str.mask(s_str.isin(["nan", "None", "None", ""]))

    dt = pd.to_datetime(s_str, format="%Y%m%d", errors="coerce")
    mask = dt.isna() & s_str.notna()
    if mask.any():
        dt2 = pd.to_datetime(s_str[mask], errors="coerce")
        dt = dt.copy()
        dt.loc[mask] = dt2
    return dt


def _empty_result():
    """返回符合输出列要求的空表。"""
    return pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )


def compute_CrowdedMomentumReversal(df):
    """
    计算 CrowdedMomentumReversal 因子。

    因子公式：
        -(RETURN_60D + HIST_PERCENTILE(TURNOVER_MA5, 252))

    其中：
    - RETURN_60D：每只股票过去 60 个交易日复权收益率，小数。
    - TURNOVER_MA5：每只股票观察日 5 日均换手率，单位百分比。
    - HIST_PERCENTILE：对每只股票自身过去 252 个交易日（含当日）内，
      当前 TURNOVER_MA5 的平均秩百分位，返回 0 到 1；
      窗口内有效值不足 252 个时返回缺失；不跨股票分组。

    输出为日频因子面板，每个交易日和证券最多一行。
    """
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
            "s_dq_amount",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_turn",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是字典，键为表名。")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 复制所需列，保持传入数据不变
    prices = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    turn = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()

    # 日期转换
    prices["trade_dt"] = _to_datetime_safe(prices["trade_dt"])
    turn["trade_dt"] = _to_datetime_safe(turn["trade_dt"])
    cal["trade_days"] = _to_datetime_safe(cal["trade_days"])

    # 数值转换
    prices["s_dq_adjclose"] = pd.to_numeric(
        prices["s_dq_adjclose"], errors="coerce"
    )
    prices["s_dq_amount"] = pd.to_numeric(prices["s_dq_amount"], errors="coerce")
    turn["s_dq_turn"] = pd.to_numeric(turn["s_dq_turn"], errors="coerce")

    # 清理关键缺失
    prices = prices.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    turn = turn.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    cal = cal.dropna(subset=["trade_days"]).copy()

    if cal.empty:
        return _empty_result()
    if prices.empty and turn.empty:
        return _empty_result()

    # 证券代码统一为字符串
    prices["instrument"] = prices["s_info_windcode"].astype(str).str.strip()
    turn["instrument"] = turn["s_info_windcode"].astype(str).str.strip()

    # 交易日历
    cal_dates = (
        cal["trade_days"].drop_duplicates().sort_values().reset_index(drop=True)
    )
    if cal_dates.empty:
        return _empty_result()

    # 合并价格与换手的观测日期，用于确定每只证券的起止范围
    obs_frames = []
    if not prices.empty:
        obs_frames.append(prices[["instrument", "trade_dt"]])
    if not turn.empty:
        obs_frames.append(turn[["instrument", "trade_dt"]])
    if not obs_frames:
        return _empty_result()

    all_obs = pd.concat(obs_frames, ignore_index=True).dropna()
    if all_obs.empty:
        return _empty_result()

    global_min = all_obs["trade_dt"].min()
    global_max = all_obs["trade_dt"].max()

    cal_panel = cal_dates[
        (cal_dates >= global_min) & (cal_dates <= global_max)
    ].copy()
    if cal_panel.empty:
        return _empty_result()

    # 每只证券的原始起止日期
    ranges = (
        all_obs.groupby("instrument")["trade_dt"]
        .agg(["min", "max"])
        .reset_index()
        .rename(columns={"min": "start_date", "max": "end_date"})
    )
    if ranges.empty:
        return _empty_result()

    # 构建证券 × 交易日的日频面板，并按每只证券自身的起止范围筛选
    cal_df = pd.DataFrame({"date": cal_panel})
    panel = ranges.merge(cal_df, how="cross")
    panel = panel[
        (panel["date"] >= panel["start_date"])
        & (panel["date"] <= panel["end_date"])
    ].copy()
    panel = panel[["date", "instrument"]].copy()
    if panel.empty:
        return _empty_result()

    # 准备价格数据
    price_use = prices[
        ["trade_dt", "instrument", "s_dq_adjclose"]
    ].rename(columns={"trade_dt": "date", "s_dq_adjclose": "adjclose"})
    price_use = price_use.dropna(subset=["date", "instrument"]).copy()
    price_use = price_use.sort_values(["date", "instrument"]).drop_duplicates(
        subset=["date", "instrument"], keep="first"
    )
    price_use["adjclose"] = price_use["adjclose"].mask(
        price_use["adjclose"].isin([float("inf"), -float("inf")]),
        float("nan"),
    )

    # 准备换手率数据
    turn_use = turn[["trade_dt", "instrument", "s_dq_turn"]].rename(
        columns={"trade_dt": "date", "s_dq_turn": "turn"}
    )
    turn_use = turn_use.dropna(subset=["date", "instrument"]).copy()
    turn_use = turn_use.sort_values(["date", "instrument"]).drop_duplicates(
        subset=["date", "instrument"], keep="first"
    )
    turn_use["turn"] = turn_use["turn"].mask(
        turn_use["turn"].isin([float("inf"), -float("inf")]),
        float("nan"),
    )

    # 关联日频面板
    panel = panel.merge(price_use, on=["date", "instrument"], how="left")
    panel = panel.merge(turn_use, on=["date", "instrument"], how="left")
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 5 日均换手率，单位保持百分比
    turnover_ma5 = (
        panel.groupby("instrument")["turn"]
        .rolling(window=5, min_periods=5)
        .mean()
        .reset_index(level=0, drop=True)
    )
    panel["turnover_ma5"] = turnover_ma5
    panel["turnover_ma5"] = panel["turnover_ma5"].mask(
        panel["turnover_ma5"].isin([float("inf"), -float("inf")]),
        float("nan"),
    )

    # 过去 60 个交易日复权收益率
    panel["adjclose_shift60"] = panel.groupby("instrument")["adjclose"].shift(60)
    denom = panel["adjclose_shift60"].mask(
        panel["adjclose_shift60"] == 0, float("nan")
    )
    panel["return_60d"] = panel["adjclose"] / denom - 1.0
    panel["return_60d"] = panel["return_60d"].mask(
        panel["return_60d"].isin([float("inf"), -float("inf")]),
        float("nan"),
    )

    # 换手率 5 日均值的 252 日历史分位：按证券分组，含当日，并列取平均秩。
    # 用滚动窗口内逐滞后比较的方式向量化计算，避免逐股票逐日循环。
    turn_series = panel["turnover_ma5"]
    inst_series = panel["instrument"]

    less = pd.Series(0, index=panel.index, dtype="int64")
    equal = pd.Series(0, index=panel.index, dtype="int64")

    for lag in range(252):
        shifted_turn = turn_series.shift(lag)
        shifted_inst = inst_series.shift(lag)
        same_inst = shifted_inst == inst_series

        less = less + ((shifted_turn < turn_series) & same_inst).astype("int64")
        equal = equal + ((shifted_turn == turn_series) & same_inst).astype("int64")

    # 平均秩百分位 = (严格小于的个数 + (等于的个数 + 1) / 2) / 窗口长度
    hist_pct = (less + (equal + 1.0) / 2.0) / 252.0

    # 窗口内有效值不足 252 个时保留缺失
    valid_count = (
        panel.groupby("instrument")["turnover_ma5"]
        .rolling(window=252, min_periods=1)
        .count()
        .reset_index(level=0, drop=True)
    )
    hist_pct = hist_pct.where(valid_count >= 252, float("nan"))
    panel["hist_pct"] = hist_pct

    # 因子：负的 60 日收益与换手率历史分位之和
    panel["factor"] = -(panel["return_60d"] + panel["hist_pct"])
    panel["factor"] = panel["factor"].mask(
        panel["factor"].isin([float("inf"), -float("inf")]),
        float("nan"),
    )

    out = panel[["date", "instrument", "factor"]].copy()
    out = out.drop_duplicates(subset=["date", "instrument"], keep="first")
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    return out
