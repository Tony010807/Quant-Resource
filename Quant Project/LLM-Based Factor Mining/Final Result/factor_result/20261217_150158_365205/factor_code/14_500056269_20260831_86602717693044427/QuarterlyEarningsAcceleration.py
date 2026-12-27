# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：单季扣非归母净利润由上游按报告期拆分或直接提供；若只有累计数据则无法计算，当日缺失。
# 假设/待确认：上年同期单季和累计扣非归母净利润字段由上游按观察时点实际可得版本提供，不使用最新修正值回填。
# 假设/待确认：行业分类使用观察日可得版本；行业等权平均日收益由同一行业代码内至少3只非缺失股票计算，不足3只则该股行业调整收益缺失。
# 假设/待确认：公告日盘后发布则从下一交易日开始累计；公告日缺失则 CAR 缺失。
# 假设/待确认：60个交易日为研究约定；缺失数据不参与横截面排名。
# 假设/待确认：用行业等权收益替代全市场宽基指数作为异常收益基准，因 Wind 目录未提供可表达全市场宽基指数日收益率的字段；该替代保留公告后异常收益机制并可由个股行业归属产生截面差异。

import pandas as pd


def compute_QuarterlyEarningsAcceleration(df):
    """
    计算 QuarterlyEarningsAcceleration 因子。

    因子口径：
        1. 单季扣非同比增速 = (Q_ADJ_NP - Q_ADJ_NP_LY) / ABS(Q_ADJ_NP_LY)；
        2. 累计扣非同比增速 = (CUM_ADJ_NP - CUM_ADJ_NP_LY) / ABS(CUM_ADJ_NP_LY)；
        3. 经营加速 = 单季扣非同比增速 - 累计扣非同比增速；
        4. 公告后行业调整累计异常收益 CAR：
           - 公告日盘后发布，从公告后第一个交易日开始；
           - 每日异常收益 = 个股日收益 - 同行业当日非缺失日收益等权均值；
           - 同行业当日至少 3 只非缺失股票才计算行业均值；
           - 窗口最多 60 个交易日，min_periods=1；
        5. factor = RANK_CS(经营加速) - RANK_CS(CAR)。

    输出为 2020-01-01 起的 A 股交易日日频数据，每行包含 date、instrument、factor。
    """

    required_columns = {
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "opdate",
            "s_qfa_deductedprofit",
            "s_fa_deductedprofit",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_close",
            "s_dq_preclose",
        ],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少字段：{missing_cols}")

    start_date = pd.Timestamp("2020-01-01")
    nan = float("nan")

    # ------------------------------------------------------------------
    # 交易日历
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    trade_days = (
        cal["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    output_days = trade_days[trade_days >= start_date]
    if output_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    max_output_date = output_days.max()

    # ------------------------------------------------------------------
    # 日行情：计算个股日收益
    # ------------------------------------------------------------------
    eod = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    eod["instrument"] = eod["s_info_windcode"].astype("string")
    eod["date"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["close"] = pd.to_numeric(eod["s_dq_close"], errors="coerce")
    eod["preclose"] = pd.to_numeric(eod["s_dq_preclose"], errors="coerce")

    eod = eod.dropna(subset=["date", "instrument"])
    eod = eod[eod["date"] <= max_output_date].copy()
    eod = (
        eod.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
    )

    eod["ret"] = eod["close"] / eod["preclose"].where(eod["preclose"].ne(0)) - 1.0
    eod["ret"] = eod["ret"].where(
        eod["close"].notna() & eod["preclose"].notna() & eod["preclose"].ne(0)
    )
    eod["ret"] = eod["ret"].replace([float("inf"), float("-inf")], nan)

    eod_ret = eod[["date", "instrument", "ret"]].copy()

    # 输出观察面板：以当日有日行情记录的 A 股证券为范围
    panel = eod.loc[eod["date"].isin(output_days), ["date", "instrument"]].copy()
    panel = (
        panel.drop_duplicates(subset=["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    panel["_row_id"] = range(len(panel))

    # ------------------------------------------------------------------
    # 行业分类映射与行业等权日收益
    # ------------------------------------------------------------------
    ind = df["AShareIndustriesClass"][required_columns["AShareIndustriesClass"]].copy()
    ind["instrument"] = ind["s_info_windcode"].astype("string")
    ind["industry_code"] = ind["wind_ind_code"].astype("string")
    ind["entry_date"] = pd.to_datetime(ind["entry_dt"], errors="coerce")
    ind["remove_date"] = pd.to_datetime(ind["remove_dt"], errors="coerce")

    ind = ind.dropna(subset=["instrument", "industry_code", "entry_date"]).copy()
    ind["industry_code"] = ind["industry_code"].replace({"": pd.NA})
    ind = ind.dropna(subset=["industry_code"])

    ind_sorted = ind.sort_values(
        ["entry_date", "instrument", "industry_code"]
    ).copy()
    eod_ret_sorted = eod_ret.sort_values(["date", "instrument"]).copy()

    ind_map = pd.merge_asof(
        eod_ret_sorted,
        ind_sorted[["instrument", "industry_code", "entry_date", "remove_date"]],
        left_on="date",
        right_on="entry_date",
        by="instrument",
        direction="backward",
    )

    # 区间有效性：remove_date 为剔除日，当日及以后视为无效
    valid_industry = ind_map["remove_date"].isna() | (
        ind_map["date"] < ind_map["remove_date"]
    )
    ind_map.loc[~valid_industry, "industry_code"] = pd.NA

    # 同一行业、同一交易日至少 3 只非缺失股票，计算等权平均收益
    ind_valid = ind_map.dropna(subset=["industry_code"]).copy()
    ind_mean = (
        ind_valid.groupby(["date", "industry_code"], dropna=False)["ret"]
        .agg(["mean", "count"])
        .reset_index()
        .rename(columns={"mean": "ind_mean"})
    )
    ind_mean = ind_mean[ind_mean["count"] >= 3].copy()

    ind_map = ind_map.merge(
        ind_mean[["date", "industry_code", "ind_mean"]],
        on=["date", "industry_code"],
        how="left",
    )

    ind_map["abnormal"] = ind_map["ret"] - ind_map["ind_mean"]
    ind_map.loc[
        ind_map["ret"].isna() | ind_map["ind_mean"].isna(), "abnormal"
    ] = nan
    ind_map["abnormal"] = ind_map["abnormal"].replace(
        [float("inf"), float("-inf")], nan
    )

    # ------------------------------------------------------------------
    # 财务数据：报告期、首次公告日、单季扣非、累计扣非
    # ------------------------------------------------------------------
    fin = df["AShareFinancialIndicator"][
        required_columns["AShareFinancialIndicator"]
    ].copy()
    fin["instrument"] = fin["s_info_windcode"].astype("string")
    fin["report_period"] = pd.to_datetime(fin["report_period"], errors="coerce")
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce")
    fin["q_np"] = pd.to_numeric(fin["s_qfa_deductedprofit"], errors="coerce")
    fin["cum_np"] = pd.to_numeric(fin["s_fa_deductedprofit"], errors="coerce")

    fin = fin.dropna(subset=["instrument", "report_period", "ann_dt"]).copy()
    fin = (
        fin.sort_values(["instrument", "report_period", "ann_dt"])
        .drop_duplicates(
            subset=["instrument", "report_period", "ann_dt"], keep="last"
        )
    )

    # 每个证券、每个报告期的首次公告日
    report_avail = (
        fin.groupby(["instrument", "report_period"], as_index=False)["ann_dt"]
        .min()
        .rename(columns={"ann_dt": "first_ann_dt"})
    )

    # 观察日可得的最新报告期：按首次公告时间推进，维护已公告报告期的最大报告期
    report_avail["_rp_int"] = report_avail["report_period"].astype("int64")
    report_avail_sorted = report_avail.sort_values(
        ["instrument", "first_ann_dt", "report_period"]
    ).copy()
    report_avail_sorted["_cummax_rp"] = report_avail_sorted.groupby("instrument")[
        "_rp_int"
    ].cummax()

    report_updates = report_avail_sorted[
        report_avail_sorted["_rp_int"] == report_avail_sorted["_cummax_rp"]
    ].copy()
    report_updates = report_updates.sort_values(
        ["first_ann_dt", "instrument", "report_period"]
    ).copy()

    # 每日选择观察日当时可得的最新报告期
    cur = pd.merge_asof(
        panel.sort_values(["date", "instrument"]),
        report_updates[["instrument", "report_period", "first_ann_dt"]],
        left_on="date",
        right_on="first_ann_dt",
        by="instrument",
        direction="backward",
    )

    # ------------------------------------------------------------------
    # 当前报告期财务值：观察日当时可得的最新版本
    # ------------------------------------------------------------------
    cur_valid_period = cur.dropna(subset=["report_period"]).copy()
    fin_sorted = fin.sort_values(["ann_dt", "instrument", "report_period"]).copy()

    cur_vals = pd.merge_asof(
        cur_valid_period.sort_values(["date", "instrument", "report_period"]),
        fin_sorted[["instrument", "report_period", "ann_dt", "q_np", "cum_np"]],
        left_on="date",
        right_on="ann_dt",
        by=["instrument", "report_period"],
        direction="backward",
    )

    cur = cur.merge(
        cur_vals[["_row_id", "q_np", "cum_np"]],
        on="_row_id",
        how="left",
    )

    # ------------------------------------------------------------------
    # 上年同期财务值：同一证券、同一报告期减一年，取观察日当时可得版本
    # ------------------------------------------------------------------
    cur["report_period_ly"] = cur["report_period"] - pd.DateOffset(years=1)

    ly_left = cur.dropna(subset=["report_period_ly"])[
        ["_row_id", "date", "instrument", "report_period_ly"]
    ].copy()
    ly_left = ly_left.rename(columns={"report_period_ly": "report_period"})
    ly_left = ly_left.sort_values(["date", "instrument", "report_period"])

    fin_ly = fin[["instrument", "report_period", "ann_dt", "q_np", "cum_np"]].rename(
        columns={"q_np": "q_np_ly", "cum_np": "cum_np_ly"}
    )
    fin_ly_sorted = fin_ly.sort_values(
        ["ann_dt", "instrument", "report_period"]
    ).copy()

    ly_vals = pd.merge_asof(
        ly_left,
        fin_ly_sorted,
        left_on="date",
        right_on="ann_dt",
        by=["instrument", "report_period"],
        direction="backward",
    )

    cur = cur.merge(
        ly_vals[["_row_id", "q_np_ly", "cum_np_ly"]],
        on="_row_id",
        how="left",
    )

    # ------------------------------------------------------------------
    # 经营加速：单季扣非同比增速 - 累计扣非同比增速
    # ------------------------------------------------------------------
    q_denom = cur["q_np_ly"].abs()
    cum_denom = cur["cum_np_ly"].abs()

    q_growth = (cur["q_np"] - cur["q_np_ly"]) / q_denom.where(q_denom > 1e-6)
    cum_growth = (cur["cum_np"] - cur["cum_np_ly"]) / cum_denom.where(
        cum_denom > 1e-6
    )

    cur["accel"] = q_growth - cum_growth
    cur["accel"] = cur["accel"].replace([float("inf"), float("-inf")], nan)

    # 横截面百分位排名：仅对当日非缺失值，并列取平均秩
    cur["rank_accel"] = cur.groupby("date")["accel"].rank(
        method="average", pct=True, na_option="keep"
    )

    # ------------------------------------------------------------------
    # 公告后行业调整累计异常收益 CAR
    # ------------------------------------------------------------------
    event = cur.loc[
        cur["first_ann_dt"].notna(), ["instrument", "first_ann_dt"]
    ].copy()
    event = event.drop_duplicates().sort_values("first_ann_dt")

    cal_future = pd.DataFrame(
        {
            "trade_date": trade_days.to_numpy(),
            "t_index": range(len(trade_days)),
        }
    ).sort_values("trade_date")

    # 公告日盘后发布，严格取公告日之后第一个交易日作为窗口起点
    event = pd.merge_asof(
        event,
        cal_future,
        left_on="first_ann_dt",
        right_on="trade_date",
        direction="forward",
        allow_exact_matches=False,
    )
    event = event.dropna(subset=["trade_date"]).rename(
        columns={"trade_date": "start_date"}
    )
    event = event[event["start_date"] <= max_output_date].copy()

    if not event.empty:
        event["t_index"] = event["t_index"].astype(int)

        offsets = pd.DataFrame({"offset": range(60)})
        window = event[["instrument", "first_ann_dt", "t_index"]].merge(
            offsets, how="cross"
        )
        window["idx"] = window["t_index"] + window["offset"]

        cal_idx = pd.DataFrame(
            {
                "date": trade_days.to_numpy(),
                "idx": range(len(trade_days)),
            }
        )
        window = window.merge(cal_idx, on="idx", how="left")
        window = window.dropna(subset=["date"])

        window = window.merge(
            ind_map[["date", "instrument", "abnormal"]],
            on=["date", "instrument"],
            how="left",
        )

        window = window.sort_values(
            ["instrument", "first_ann_dt", "idx"]
        ).reset_index(drop=True)

        # 每个公告事件内按交易日累计异常收益，min_periods=1，缺失日跳过
        car_series = (
            window.groupby(["instrument", "first_ann_dt"], sort=False)["abnormal"]
            .expanding(min_periods=1)
            .sum()
        )
        car_series = car_series.reset_index(level=[0, 1], drop=True)
        window["car"] = car_series

        car_table = window[
            ["instrument", "first_ann_dt", "date", "car"]
        ].copy()
    else:
        car_table = pd.DataFrame(
            columns=["instrument", "first_ann_dt", "date", "car"]
        )

    # 仅当观察日落在公告后 60 个交易日内时，CAR 才有匹配值
    cur = cur.merge(
        car_table, on=["instrument", "first_ann_dt", "date"], how="left"
    )

    cur["rank_car"] = cur.groupby("date")["car"].rank(
        method="average", pct=True, na_option="keep"
    )

    # ------------------------------------------------------------------
    # 最终因子
    # ------------------------------------------------------------------
    cur["factor"] = cur["rank_accel"] - cur["rank_car"]
    cur["factor"] = cur["factor"].replace([float("inf"), float("-inf")], nan)

    out = cur.loc[
        cur["date"] >= start_date, ["date", "instrument", "factor"]
    ].copy()
    out = (
        out.drop_duplicates(subset=["date", "instrument"], keep="last")
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    return out[["date", "instrument", "factor"]]
