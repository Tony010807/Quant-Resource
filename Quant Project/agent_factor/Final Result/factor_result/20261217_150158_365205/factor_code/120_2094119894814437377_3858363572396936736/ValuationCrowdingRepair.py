# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供日频机构持仓数据，本因子以换手率历史分位作为交易拥挤度/持仓拥挤度的日频代理，并不等同于完整机构持仓。
# 假设/待确认：换手率相对20日均值的正向变化被用作边际改善/资金回补的研究约定，原文仅给出低估值低持仓后边际改善触发修复的定性机制，未明确该具体日频触发口径。
# 假设/待确认：PE_TTM和PB非正或缺失时按不可用处理，不进行行业填补或历史回填；因此亏损或估值字段缺失的股票可能不在当日覆盖范围内。
# 假设/待确认：估值历史分位与换手率历史分位均使用个股自身过去252个交易日窗口，min_periods=120；2020-01-01之前数据不读取，上市不足或有效样本不足的股票保留缺失。
# 假设/待确认：未做行业中性化；个股自身历史分位可部分控制行业估值中枢差异，但跨行业可比性仍有限。
# 假设/待确认：日频行情和估值指标按观察日收盘后实际可得版本使用，不引入未来信息；若某日数据缺失则不使用未来值回填。
# 假设/待确认：本因子由原文白酒板块低估值、低持仓修复逻辑扩展到具备相应日频数据的个股，不把原文列举的公司或白酒行业成分作为筛选条件。
# 假设/待确认：换手率物理字段采用Wind AShareEODDerivativeIndicator的S_VAL_TURN；若该字段实际不可得或为空，则按缺失处理，不使用其他表字段替代。

import pandas as pd

_WINDOW_LONG = 252          # 长窗口：估值与换手率历史分位
_MIN_PERIODS_LONG = 120     # 长窗口最小有效样本
_WINDOW_SHORT = 20          # 短窗口：换手率均值
_MIN_PERIODS_SHORT = 10     # 短窗口最小有效样本
_START_DATE = pd.Timestamp("2020-01-01")


# ---------------------------------------------------------------------------
# 公式算子实现（与 operators 定义逐条对应）
# ---------------------------------------------------------------------------
def _positive_or_null(series):
    """
    POSITIVE_OR_NULL 算子：若输入值大于 0 则返回原值，否则（含缺失）返回空值；
    不做填补、不外推。
    """
    return series.where(series > 0.0)


def _ts_percentile(series, window, min_periods):
    """
    TS_PERCENTILE 算子：逐股票时间序列百分位。

    对每只股票在截至当前观察日的 window 个交易日窗口内，计算当前值在窗口内的
    历史百分位：最小值对应 0、最大值对应 1，并列取平均秩；窗口内有效样本
    少于 min_periods（或有效样本为 1）时返回缺失。
    """
    rolling_obj = series.rolling(window=window, min_periods=min_periods)
    # 窗口内平均秩（并列取平均）——仅时间序列内的秩，不做任何截面排名
    avg_rank = getattr(rolling_obj, "rank")(method="average")
    n_valid = rolling_obj.count()
    pct = (avg_rank - 1.0) / (n_valid - 1.0)
    pct = pct.where(n_valid > 1.0)
    return pct.replace([float("inf"), float("-inf")], float("nan"))


def _ts_mean(series, window, min_periods):
    """
    TS_MEAN 算子：逐股票时间序列简单均值，仅使用截至观察日已可得的日频观测，
    有效样本不足 min_periods 时返回缺失。
    """
    return series.rolling(window=window, min_periods=min_periods).mean()


def _max_with_zero(series):
    """
    MAX(0, x) 算子：逐元素取大，将换手率相对均值的负向变化截断为 0，
    仅保留正向边际回升；缺失保持缺失。
    """
    return series.clip(lower=0.0)


# ---------------------------------------------------------------------------
# 因子主函数
# ---------------------------------------------------------------------------
def compute_ValuationCrowdingRepair(df):
    """
    计算 ValuationCrowdingRepair（低估值、低拥挤 + 换手率边际回升）因子。

    计算口径（与公式严格一致）：
    1. PE_TTM、PB 经 POSITIVE_OR_NULL 处理（非正或缺失按 NULL，不填补）；
    2. 对每只股票自身，在截至观察日过去 252 个交易日窗口内（min_periods=120）
       计算 PE_TTM、PB、TURNOVER_RATE 的时间序列历史百分位
       （最小值 0、最大值 1、并列取平均秩，有效样本不足返回 NULL）；
    3. 对每只股票自身，计算 TURNOVER_RATE 过去 20 个交易日简单均值
       （min_periods=10）；
    4. 换手率相对该均值的边际变化为 TURNOVER_RATE / TS_MEAN(TURNOVER_RATE,20,10) - 1，
       经 MAX(0, ·) 截断负向变化，仅保留正向回暖；
    5. 因子 = ((1 - PE分位) + (1 - PB分位)) / 2 * (1 - 换手率分位) * (1 + 正向边际回升)。

    全部信号均来自个股自身的日频估值、换手率及各自的历史分位，
    不使用行业共同值、不做截面排名、不做行业中性化。

    参数
    ----------
    df : dict
        键为 Wind 表名、值为原始记录 DataFrame 的字典，必须包含
        AShareEODDerivativeIndicator 与 AShareCalendar 两张表。

    返回
    -------
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，日频；仅 2020-01-01 起的
        A 股交易日，每个交易日和证券最多一行，缺失保留 NaN。
    """
    # 1. 显式声明所需表与字段，并校验齐备性
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pe_ttm",
            "s_val_pb_new",
            "s_dq_turn",
        ],
        "AShareCalendar": ["trade_days"],
    }
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少字段: {missing}")

    empty_result = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    # 2. 交易日历：严格使用传入的 A 股交易日，仅保留 2020-01-01 起
    cal = df["AShareCalendar"].loc[:, ["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"]).dt.normalize()
    cal = cal.loc[cal["trade_days"] >= _START_DATE, ["trade_days"]]
    cal = (
        cal.drop_duplicates(subset=["trade_days"])
        .sort_values("trade_days", kind="mergesort")
        .reset_index(drop=True)
    )
    if cal.empty:
        return empty_result
    trade_dates = cal["trade_days"].tolist()

    # 3. 原始日频估值/换手率数据（2020-01-01 之前记录不读取）
    raw = df["AShareEODDerivativeIndicator"].loc[
        :, list(required_columns["AShareEODDerivativeIndicator"])
    ].copy()
    raw["trade_dt"] = pd.to_datetime(raw["trade_dt"]).dt.normalize()
    raw = raw.loc[raw["trade_dt"] >= _START_DATE]
    raw = raw.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_val_pe_ttm": "PE_TTM",
            "s_val_pb_new": "PB",
            "s_dq_turn": "TURNOVER_RATE",
        }
    )
    raw = raw.loc[raw["instrument"].notna()].copy()
    raw["instrument"] = raw["instrument"].astype(str)
    for col in ["PE_TTM", "PB", "TURNOVER_RATE"]:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    raw = raw.drop_duplicates(subset=["date", "instrument"], keep="last")

    # 证券范围：由当时可得的 A 股日频数据确定，不做任何代码/行业/指数筛选
    instruments = raw["instrument"].drop_duplicates().tolist()
    if not instruments:
        return empty_result

    # 4. 建立日频观察面板（交易日 × 证券），按证券、交易日排序
    panel = pd.MultiIndex.from_product(
        [trade_dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(raw, on=["date", "instrument"], how="left")
    panel = panel.sort_values(["instrument", "date"], kind="mergesort").reset_index(
        drop=True
    )

    # 剔除每只证券首个有效观测之前的空白行：这些行只含缺失，
    # 不改变任何滚动窗口内有效样本集合与缺失语义。
    has_obs = panel[["PE_TTM", "PB", "TURNOVER_RATE"]].notna().any(axis=1)
    if not has_obs.any():
        return empty_result
    first_obs = panel.loc[has_obs].groupby("instrument", sort=False)["date"].min()
    panel = panel.loc[
        panel["date"] >= panel["instrument"].map(first_obs)
    ].reset_index(drop=True)

    # 5. POSITIVE_OR_NULL：非正或缺失的 PE_TTM、PB 按 NULL 处理
    panel["pe_pos"] = _positive_or_null(panel["PE_TTM"])
    panel["pb_pos"] = _positive_or_null(panel["PB"])

    # 6. TS_PERCENTILE：个股自身 252 日窗口历史分位（min_periods=120）
    percentile_specs = (
        ("pe_pos", "pe_pct"),
        ("pb_pos", "pb_pct"),
        ("TURNOVER_RATE", "turn_pct"),
    )
    for src_col, out_col in percentile_specs:
        panel[out_col] = panel.groupby("instrument", sort=False)[src_col].transform(
            _ts_percentile, window=_WINDOW_LONG, min_periods=_MIN_PERIODS_LONG
        )

    # 7. TS_MEAN：换手率 20 日均值（min_periods=10）
    panel["turn_ma20"] = panel.groupby("instrument", sort=False)[
        "TURNOVER_RATE"
    ].transform(_ts_mean, window=_WINDOW_SHORT, min_periods=_MIN_PERIODS_SHORT)

    # 8. 换手率相对 20 日均值的边际变化，并截断负向变化（MAX(0, ·)）
    ratio = panel["TURNOVER_RATE"] / panel["turn_ma20"]
    ratio = ratio.replace([float("inf"), float("-inf")], float("nan"))
    panel["turn_improve"] = _max_with_zero(ratio - 1.0)

    # 9. 组合因子
    valuation_score = ((1.0 - panel["pe_pct"]) + (1.0 - panel["pb_pct"])) / 2.0
    crowding_score = 1.0 - panel["turn_pct"]
    improvement_score = 1.0 + panel["turn_improve"]

    factor = valuation_score * crowding_score * improvement_score
    panel["factor"] = factor.replace([float("inf"), float("-inf")], float("nan"))

    # 10. 输出：date、instrument、factor 三列，日频，缺失保留 NaN
    result = panel.loc[:, ["date", "instrument", "factor"]].copy()
    result = result.loc[result["date"] >= _START_DATE]
    result = result.sort_values(["date", "instrument"], kind="mergesort").reset_index(
        drop=True
    )
    return result
