# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：用扣非TTM归母净利润作为正常化盈利代理，剔除一次性投资收益和公允价值变动等非经常项目。
# 假设/待确认：总市值用收盘价×总股本近似；若总股本缺失则当日不计算。
# 假设/待确认：TTM盈利按观察日实际可得版本对齐，不使用未来修正值。

import pandas as pd


def compute_AdjustedEarningsYield(df):
    """
    计算扣非 TTM 归母净利润收益率（AdjustedEarningsYield）。

    公式：
        safe_div(ADJ_TTM_NP, CLOSE * TOTAL_SHARES)

    其中：
    - ADJ_TTM_NP：按观察日实际可得版本对齐的扣非 TTM 归母净利润；
    - CLOSE：当日收盘价；
    - TOTAL_SHARES：当日总股本，Wind 字段 tot_shr_today 单位为万股，
      需乘以 10000 转换为股后再计算市值。

    财务累计值按报告期拆分为单季值，再按最近四个季度匹配求和得到 TTM。
    所有财务版本均只使用观察日及以前已经公告的数据，不使用未来修正值。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "tot_shr_today"],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_deductedprofit",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表及字段完整性。
    if not isinstance(df, dict):
        raise ValueError("df 必须是包含 Wind 原始表的字典。")
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"输入表 {table} 必须是 DataFrame。")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"输入表 {table} 缺少字段：{missing_cols}")

    def _to_datetime_series(series):
        """兼容 8 位日期字符串、普通日期字符串与 datetime 类型。"""
        raw = series.astype("string").str.strip()
        raw = raw.str.replace(r"\.0$", "", regex=True)
        result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")

        mask8 = raw.str.fullmatch(r"\d{8}", na=False)
        if mask8.any():
            result.loc[mask8] = pd.to_datetime(
                raw.loc[mask8], format="%Y%m%d", errors="coerce"
            )

        mask_other = raw.notna() & (~mask8)
        if mask_other.any():
            result.loc[mask_other] = pd.to_datetime(
                raw.loc[mask_other], errors="coerce"
            )
        return result

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # -------------------------
    # 交易日历
    # -------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = _to_datetime_series(cal["trade_days"])
    cal = cal.dropna(subset=["date"])
    cal = cal[cal["date"] >= pd.Timestamp("2020-01-01")]
    cal = cal[["date"]].drop_duplicates().sort_values("date").reset_index(drop=True)

    if cal.empty:
        return empty_result

    calendar_dates = cal["date"]

    # -------------------------
    # 日行情：收盘价，并确定证券观察区间
    # -------------------------
    prices = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_close"]
    ].copy()
    prices["instrument"] = prices["s_info_windcode"].astype("string").str.strip()
    prices["date"] = _to_datetime_series(prices["trade_dt"])
    prices["close"] = pd.to_numeric(prices["s_dq_close"], errors="coerce")

    prices = prices.dropna(subset=["instrument", "date"])
    prices = prices[prices["date"] >= pd.Timestamp("2020-01-01")]
    prices = prices[prices["date"].isin(calendar_dates)]

    if prices.empty:
        return empty_result

    # 同一证券同一交易日的重复记录按确定性顺序保留最后一条，避免依赖查询顺序。
    prices = prices.sort_values(
        ["date", "instrument", "close"], kind="mergesort"
    ).drop_duplicates(["date", "instrument"], keep="last")

    sec_range = prices.groupby("instrument", as_index=False).agg(
        start_date=("date", "min"),
        end_date=("date", "max"),
    )

    # 在证券首末观察日之间补齐日历交易日，缺失行情保留为 NaN。
    panel = sec_range.merge(cal[["date"]], how="cross")
    panel = panel[
        (panel["date"] >= panel["start_date"])
        & (panel["date"] <= panel["end_date"])
    ]
    panel = (
        panel[["date", "instrument"]]
        .drop_duplicates()
        .sort_values(["date", "instrument"], kind="mergesort")
        .reset_index(drop=True)
    )

    panel = panel.merge(
        prices[["date", "instrument", "close"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )

    # -------------------------
    # 总股本
    # Wind 字段 tot_shr_today 单位为万股，转换为股。
    # -------------------------
    shares = df["AShareEODDerivativeIndicator"][
        ["s_info_windcode", "trade_dt", "tot_shr_today"]
    ].copy()
    shares["instrument"] = shares["s_info_windcode"].astype("string").str.strip()
    shares["date"] = _to_datetime_series(shares["trade_dt"])
    shares["total_shares"] = pd.to_numeric(
        shares["tot_shr_today"], errors="coerce"
    ) * 10000.0

    shares = shares.dropna(subset=["instrument", "date"])
    shares = shares[shares["date"] >= pd.Timestamp("2020-01-01")]
    shares = shares.sort_values(
        ["date", "instrument", "total_shares"], kind="mergesort"
    ).drop_duplicates(["date", "instrument"], keep="last")

    panel = panel.merge(
        shares[["date", "instrument", "total_shares"]],
        on=["date", "instrument"],
        how="left",
        sort=False,
    )

    # -------------------------
    # 财务数据：扣非归母净利润累计值
    # -------------------------
    fin = df["AShareFinancialIndicator"][
        ["s_info_windcode", "report_period", "ann_dt", "s_fa_deductedprofit"]
    ].copy()
    fin["instrument"] = fin["s_info_windcode"].astype("string").str.strip()
    fin["ann_dt"] = _to_datetime_series(fin["ann_dt"])
    fin["report_period"] = _to_datetime_series(fin["report_period"])
    fin["adj_value"] = pd.to_numeric(fin["s_fa_deductedprofit"], errors="coerce")

    fin = fin.dropna(subset=["instrument", "ann_dt", "report_period"])
    fin = fin[fin["report_period"].dt.is_quarter_end].copy()

    # 季度序号：Q1=year*4+0, Q2=year*4+1, Q3=year*4+2, Q4=year*4+3。
    fin["qidx"] = (
        fin["report_period"].dt.year * 4
        + fin["report_period"].dt.quarter
        - 1
    ).astype("float64")

    # 非有限值转为 NaN。
    fin["adj_value"] = fin["adj_value"].mask(
        fin["adj_value"].abs() == float("inf")
    )
    fin = fin.dropna(subset=["qidx"])

    if fin.empty:
        panel["adj_ttm_np"] = float("nan")
    else:
        # 每个报告期首次可得的公告日，用于判定观察日最新报告期。
        first_avail = (
            fin.groupby(["instrument", "qidx"], as_index=False)["ann_dt"]
            .min()
            .sort_values(["instrument", "ann_dt", "qidx"], kind="mergesort")
        )
        first_avail["qidx0"] = first_avail.groupby("instrument")["qidx"].cummax()

        # 同一公告日若出现多个报告期，保留累计最大季度序号。
        period_avail = first_avail.drop_duplicates(
            ["instrument", "ann_dt"], keep="last"
        )
        period_avail = period_avail.rename(columns={"ann_dt": "avail_date"})
        period_avail = period_avail[
            ["avail_date", "instrument", "qidx0"]
        ].sort_values(["avail_date", "instrument"], kind="mergesort")

        panel = panel.reset_index(drop=True)
        panel["_row_id"] = range(len(panel))

        # 按观察日匹配当时最新可得的报告期。
        left_latest = panel.sort_values(
            ["date", "instrument"], kind="mergesort"
        )
        latest = pd.merge_asof(
            left_latest,
            period_avail,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
        latest = latest.sort_values("_row_id", kind="mergesort").reset_index(
            drop=True
        )
        panel = latest

        # 仅保留有数值的财务版本用于累计值匹配；公告可得性仍由 fin 全表决定。
        fin_val = fin.dropna(subset=["adj_value"]).copy()
        fin_val = fin_val.sort_values(
            ["ann_dt", "instrument", "qidx", "adj_value"], kind="mergesort"
        ).drop_duplicates(["instrument", "qidx", "ann_dt"], keep="last")
        fin_val = fin_val[
            ["ann_dt", "instrument", "qidx", "adj_value"]
        ].sort_values(["ann_dt", "instrument", "qidx"], kind="mergesort")

        # 初始化最近 5 个季度的累计扣非净利润：当前季度及向前四个季度。
        for lag in range(5):
            panel[f"cum_{lag}"] = float("nan")

        if not fin_val.empty:
            for lag in range(5):
                target = panel.loc[
                    panel["qidx0"].notna(),
                    ["date", "instrument", "_row_id", "qidx0"],
                ].copy()
                if target.empty:
                    continue

                target["qidx"] = target["qidx0"] - float(lag)
                target = target.sort_values(
                    ["date", "instrument", "qidx"], kind="mergesort"
                )

                matched = pd.merge_asof(
                    target,
                    fin_val,
                    left_on="date",
                    right_on="ann_dt",
                    by=["instrument", "qidx"],
                    direction="backward",
                )
                matched = matched.sort_values(
                    "_row_id", kind="mergesort"
                ).reset_index(drop=True)

                if not matched.empty:
                    panel.loc[
                        matched["_row_id"].to_numpy(), f"cum_{lag}"
                    ] = matched["adj_value"].to_numpy()

        # 将累计值拆为单季值：Q1 直接用累计值，Q2-Q4 扣同财年上季累计值。
        # 最近四个季度为 lag=0,1,2,3；对于非 Q1，需要 lag+1 的上季累计值。
        single_series = []
        for lag in range(4):
            current_mod = (panel["qidx0"] - float(lag)) % 4.0
            need_subtract = current_mod != 0.0

            single = panel[f"cum_{lag}"].copy()
            single = single.where(
                ~need_subtract,
                panel[f"cum_{lag}"] - panel[f"cum_{lag + 1}"],
            )
            single_series.append(single.rename(f"single_{lag}"))

        if single_series:
            singles = pd.concat(single_series, axis=1)
            # 任一所需季度缺失时，TTM 保持缺失。
            panel["adj_ttm_np"] = singles.sum(axis=1, skipna=False)
        else:
            panel["adj_ttm_np"] = float("nan")

    # -------------------------
    # 因子计算
    # -------------------------
    denominator = panel["close"] * panel["total_shares"]
    factor = panel["adj_ttm_np"] / denominator

    # safe_div：分母绝对值过小或缺失时返回缺失。
    factor = factor.where(denominator.abs() > 1e-6)
    factor = factor.mask(factor.abs() == float("inf"))
    panel["factor"] = pd.to_numeric(factor, errors="coerce")

    result = panel[["date", "instrument", "factor"]].copy()
    result = result[result["date"] >= pd.Timestamp("2020-01-01")]
    result = (
        result.sort_values(["date", "instrument"], kind="mergesort")
        .drop_duplicates(["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    return result[["date", "instrument", "factor"]]
