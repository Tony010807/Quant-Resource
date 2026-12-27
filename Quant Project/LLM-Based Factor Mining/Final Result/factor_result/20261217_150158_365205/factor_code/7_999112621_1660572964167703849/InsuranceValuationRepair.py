# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：上一版因AShareInsuranceIndicator无法映射公司口径每股内含价值EVPS而失败；本版删除P/EV及EVPS输入，不使用寿险子口径或总股本单独换算EVPS。
# 假设/待确认：P/B和P/E是原文估值表中同样列示的估值口径，作为EVPS不可得时的日频替代估值锚；该替代属于数据可得性下的研究约定，不声称原文以P/B、P/E替代P/EV。
# 假设/待确认：净利润同比作为核心盈利改善的通用代理；原文还提及NBV、营运利润等保险指标，但本定义不额外引入不可稳定对齐的专属低频字段。
# 假设/待确认：PB、PE非正或缺失时该股票当日不参与排名；不插值、不回填。
# 假设/待确认：财务同比按观察日实际可得版本对齐；若无同口径上年同期基数或公告日不可得，则保留缺失。
# 假设/待确认：估值分位和盈利改善分位等权相加为研究约定，不代表原文权重或收益承诺。
# 假设/待确认：排名在同一交易日全部有效股票中进行，不使用案例公司代码、案例数值、行业成分或固定股票池作为参数。

import pandas as pd


def compute_InsuranceValuationRepair(df):
    """
    计算保险估值修复因子 InsuranceValuationRepair。

    因子定义：
        -1 * (CS_RANK_PCT(PB) + CS_RANK_PCT(PE)) / 2 + CS_RANK_PCT(NET_PROFIT_YOY)

    其中：
        PB、PE 为观察日日度估值快照，仅正值有效；
        NET_PROFIT_YOY 为观察日当时最新已披露报告期的净利润同比增速；
        每个交易日仅对 PB、PE、NET_PROFIT_YOY 均有效且 PB/PE 为正的同一批股票
        构建统一截面，并分别计算三个截面百分位排名；
        PB、PE 排名取负向，净利润同比排名取正向。

    输出为 2020-01-01 起的 A 股交易日日频数据，列仅含 date、instrument、factor。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode", "trade_dt", "s_val_pb_new", "s_val_pe"
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode", "report_period", "ann_dt", "s_fa_yoynetprofit", "opdate"
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与字段是否齐备
    for table, cols in required_columns.items():
        if table not in df or not isinstance(df[table], pd.DataFrame):
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少字段: {missing}")

    def _parse_date(series):
        """统一解析 Wind 日期字段，兼容 YYYYMMDD、YYYY-MM-DD 及带时间戳格式。"""
        s = series.astype("string").str.strip()
        s = s.str.replace(r"\.0$", "", regex=True)
        return pd.to_datetime(s, errors="coerce", format="mixed")

    # 交易日历：仅保留 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _parse_date(cal["trade_days"])
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()

    start_date = pd.Timestamp("2020-01-01")
    trade_days = trade_days[trade_days >= start_date]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    end_date = trade_days.max()

    # 日度估值快照
    eod = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()
    eod["date"] = _parse_date(eod["trade_dt"])
    eod["instrument"] = eod["s_info_windcode"].astype("string")
    eod["pb"] = pd.to_numeric(eod["s_val_pb_new"], errors="coerce")
    eod["pe"] = pd.to_numeric(eod["s_val_pe"], errors="coerce")

    for col in ["pb", "pe"]:
        eod[col] = eod[col].replace([float("inf"), float("-inf")], float("nan"))
        eod.loc[eod[col] <= 0, col] = float("nan")

    eod = eod.dropna(subset=["date", "instrument"])
    eod = eod[eod["date"].isin(trade_days)]
    eod = eod[(eod["date"] >= start_date) & (eod["date"] <= end_date)]
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 同一证券同一交易日保留一条日度估值快照
    eod = eod.sort_values(
        ["date", "instrument", "pb", "pe"], na_position="last"
    ).drop_duplicates(["date", "instrument"], keep="first")

    panel = eod[["date", "instrument", "pb", "pe"]].copy()
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel["_row_id"] = range(len(panel))

    # 财务指标：净利润同比，按公告日对齐当时可得的最新报告期版本
    fin = df["AShareFinancialIndicator"][
        required_columns["AShareFinancialIndicator"]
    ].copy()
    fin["instrument"] = fin["s_info_windcode"].astype("string")
    fin["report_period"] = _parse_date(fin["report_period"])
    fin["ann_dt"] = _parse_date(fin["ann_dt"])
    fin["opdate"] = _parse_date(fin["opdate"])
    fin["yoy"] = pd.to_numeric(fin["s_fa_yoynetprofit"], errors="coerce")
    fin["yoy"] = fin["yoy"].replace([float("inf"), float("-inf")], float("nan"))

    fin = fin.dropna(subset=["instrument", "report_period", "ann_dt"]).copy()

    max_obs_date = panel["date"].max()
    fin = fin[
        (fin["ann_dt"] >= start_date)
        & (fin["ann_dt"] <= max_obs_date)
    ].copy()

    if fin.empty:
        panel["yoy"] = float("nan")
    else:
        # 同一证券、报告期、公告日下确定唯一版本；opdate 用于同一公告日的确定性选择
        fin = fin.sort_values(
            ["ann_dt", "instrument", "report_period", "opdate", "yoy"],
            na_position="first"
        ).reset_index(drop=True)
        fin = fin.drop_duplicates(
            ["instrument", "report_period", "ann_dt"], keep="last"
        )

        # 每个报告期首次可得日期
        period_avail = fin.groupby(
            ["instrument", "report_period"], as_index=False
        )["ann_dt"].min()
        period_avail = period_avail.rename(columns={"ann_dt": "avail_date"})
        period_avail = period_avail.sort_values(
            ["instrument", "avail_date", "report_period"]
        ).reset_index(drop=True)

        # 用累计最大报告期确定观察日当时最新已披露报告期
        period_avail["_period_ns"] = period_avail["report_period"].astype("int64")
        period_avail["_latest_ns"] = period_avail.groupby(
            "instrument", sort=False
        )["_period_ns"].cummax()
        period_avail["latest_report_period"] = pd.to_datetime(
            period_avail["_latest_ns"], unit="ns", errors="coerce"
        )
        period_avail = period_avail.drop(
            columns=["_period_ns", "_latest_ns"]
        )

        period_avail = period_avail.sort_values(
            ["instrument", "avail_date", "report_period"]
        ).drop_duplicates(["instrument", "avail_date"], keep="last")

        step = period_avail[
            ["avail_date", "instrument", "latest_report_period"]
        ].sort_values(["avail_date", "instrument"]).reset_index(drop=True)

        # 观察日 -> 当时最新已披露报告期
        panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            step,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward"
        )

        # 最新报告期 -> 该报告期在观察日当时最新可得版本
        left = panel.loc[
            panel["latest_report_period"].notna(),
            ["_row_id", "date", "instrument", "latest_report_period"]
        ].copy()
        left = left.rename(columns={"latest_report_period": "report_period"})
        left = left.sort_values(
            ["date", "instrument", "report_period"]
        ).reset_index(drop=True)

        right = fin[
            ["ann_dt", "instrument", "report_period", "yoy"]
        ].sort_values(["ann_dt", "instrument", "report_period"]).reset_index(drop=True)

        if left.empty:
            panel["yoy"] = float("nan")
        else:
            yoy_match = pd.merge_asof(
                left,
                right,
                left_on="date",
                right_on="ann_dt",
                by=["instrument", "report_period"],
                direction="backward"
            )
            yoy_match = yoy_match[["_row_id", "yoy"]]
            panel = panel.merge(
                yoy_match, on="_row_id", how="left", validate="one_to_one"
            )

    # 统一截面：PB、PE、净利润同比均有效且 PB/PE 为正
    valid_mask = (
        panel["pb"].notna()
        & panel["pe"].notna()
        & panel["yoy"].notna()
        & (panel["pb"] > 0)
        & (panel["pe"] > 0)
    )

    valid = panel.loc[
        valid_mask, ["_row_id", "date", "pb", "pe", "yoy"]
    ].copy()

    if valid.empty:
        panel["factor"] = float("nan")
    else:
        # 在同一批三列均有效的股票内计算截面百分位排名
        valid["pb_rank"] = valid.groupby("date", sort=False)["pb"].rank(
            method="average", pct=True, na_option="keep"
        )
        valid["pe_rank"] = valid.groupby("date", sort=False)["pe"].rank(
            method="average", pct=True, na_option="keep"
        )
        valid["yoy_rank"] = valid.groupby("date", sort=False)["yoy"].rank(
            method="average", pct=True, na_option="keep"
        )

        valid["factor"] = (
            -1.0 * (valid["pb_rank"] + valid["pe_rank"]) / 2.0
            + valid["yoy_rank"]
        )
        valid["factor"] = valid["factor"].replace(
            [float("inf"), float("-inf")], float("nan")
        )

        factor_map = valid.set_index("_row_id")["factor"]
        panel["factor"] = panel["_row_id"].map(factor_map)

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)
    out["factor"] = out["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    return out
