# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以已公告且已除权的过去12个月现金分红作为DPS_TTM，不预测未来分红；若含特别股息且无法标记剔除，可能高估可持续性。
# 假设/待确认：TTM每股收益和TTM每股经营现金流采用观察日实际可得的最新报告版本，不使用事后修订或全样本回填。
# 假设/待确认：用MIN(1, OCF_TTM_PS/DPS_TTM)和MIN(1, EPS_TTM/DPS_TTM)作为派息可持续性的研究约定：覆盖超过股息不再额外加分，覆盖不足按比例折价，负覆盖归零。
# 假设/待确认：收盘价与每股分红需同币种、同股本口径；若分红含税或存在不同股份类别，按上游统一口径处理。
# 假设/待确认：DPS_TTM非正、收盘价缺失、TTM财务数据缺失或停牌导致价格不可用时，该股票当日不产生有效信号，不做插值或借用案例值。
# 假设/待确认：高股息率仍可能反映经营困境或未来削减分红；上述覆盖约束只能部分缓解价值陷阱风险，不能保证股息持续。

import pandas as pd


def compute_SustainableDividendYield(df):
    """
    计算可持续股息收益率因子。

    因子公式：
        (DPS_TTM / CLOSE) *
        MAX(0, MIN(1, OCF_TTM_PS / DPS_TTM)) *
        MAX(0, MIN(1, EPS_TTM / DPS_TTM))

    其中：
        DPS_TTM     为观察日往前 12 个月已公告且已除权的税前每股现金分红合计；
        CLOSE       为观察日未复权日收盘价；
        OCF_TTM_PS  为观察日最新可得报告对应的 TTM 每股经营活动现金流量净额；
        EPS_TTM     为观察日最新可得报告对应的 TTM 基本每股收益。

    返回列：date、instrument、factor。
    """

    required_columns = {
        "AShareDividend": [
            "s_info_windcode",
            "cash_dvd_per_sh_pre_tax",
            "report_period",
            "ann_dt",
            "ex_dt",
            "crncy_code",
            "s_div_progress",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_close",
            "s_dq_tradestatus",
            "crncy_code",
        ],
        "AShareFinancialIndicator": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "s_fa_eps_basic",
            "s_fa_ocfps",
            "crncy_code",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 独立复制，保持传入数据不变
    div = df["AShareDividend"].copy()
    prices = df["AShareEODPrices"].copy()
    fin = df["AShareFinancialIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期类型转换
    div["ex_dt"] = pd.to_datetime(div["ex_dt"], errors="coerce")
    div["ann_dt"] = pd.to_datetime(div["ann_dt"], errors="coerce")
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce")
    fin["report_period"] = pd.to_datetime(fin["report_period"], errors="coerce")
    fin["ann_dt"] = pd.to_datetime(fin["ann_dt"], errors="coerce")
    fin["opdate"] = pd.to_datetime(fin["opdate"], errors="coerce")
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")

    # 交易日历：仅保留 2020-01-01 及之后的 A 股交易日
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")]

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 价格面板
    # ------------------------------------------------------------------
    prices["s_dq_close"] = pd.to_numeric(prices["s_dq_close"], errors="coerce")
    prices["crncy_code"] = (
        prices["crncy_code"]
        .astype(str)
        .str.strip()
        .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
    )
    prices = prices.dropna(subset=["s_info_windcode", "trade_dt", "crncy_code"]).copy()
    prices = prices[prices["trade_dt"].isin(trade_days)].copy()

    if prices.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    prices["instrument"] = prices["s_info_windcode"].astype(str)
    prices["date"] = prices["trade_dt"]
    prices["close"] = prices["s_dq_close"]

    prices = prices[["instrument", "date", "close", "crncy_code"]].copy()
    # 同一证券同一交易日最多保留一行；优先保留有效收盘价
    prices = prices.sort_values(
        ["instrument", "date", "close"], na_position="first"
    ).drop_duplicates(subset=["instrument", "date"], keep="last")
    prices.loc[prices["close"] <= 0, "close"] = float("nan")

    panel = prices[["date", "instrument", "crncy_code", "close"]].copy()
    panel = panel.reset_index(drop=True)
    panel["row_id"] = panel.index

    # ------------------------------------------------------------------
    # DPS_TTM：过去 12 个月已公告且已除权的税前每股现金分红合计
    # ------------------------------------------------------------------
    div["cash_dvd_per_sh_pre_tax"] = pd.to_numeric(
        div["cash_dvd_per_sh_pre_tax"], errors="coerce"
    )
    div["crncy_code"] = (
        div["crncy_code"]
        .astype(str)
        .str.strip()
        .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
    )
    div = div.dropna(
        subset=[
            "s_info_windcode",
            "ex_dt",
            "ann_dt",
            "cash_dvd_per_sh_pre_tax",
            "crncy_code",
        ]
    ).copy()

    if div.empty:
        panel["dps_ttm"] = float("nan")
    else:
        div["instrument"] = div["s_info_windcode"].astype(str)
        div["amount"] = div["cash_dvd_per_sh_pre_tax"]

        # 分红进入窗口的起点：公告日与除权日孰晚；退出窗口的终点：除权日 + 12 个月
        div["start"] = div[["ex_dt", "ann_dt"]].max(axis=1)
        div["end"] = div["ex_dt"] + pd.DateOffset(months=12)
        div = div[div["start"] < div["end"]].copy()

        pos = div[["instrument", "crncy_code", "start", "amount"]].rename(
            columns={"start": "date", "amount": "delta"}
        )
        neg = div[["instrument", "crncy_code", "end", "amount"]].copy()
        neg["delta"] = -neg["amount"]
        neg = neg[["instrument", "crncy_code", "end", "delta"]].rename(
            columns={"end": "date"}
        )

        events = pd.concat([pos, neg], ignore_index=True)
        events = (
            events.groupby(["instrument", "crncy_code", "date"], as_index=False)["delta"]
            .sum()
            .sort_values(["instrument", "crncy_code", "date"])
        )
        events["dps_ttm"] = events.groupby(["instrument", "crncy_code"])["delta"].cumsum()
        dps_events = events[["instrument", "crncy_code", "date", "dps_ttm"]].copy()

        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument", "crncy_code"]),
            dps_events.sort_values(["date", "instrument", "crncy_code"]),
            on="date",
            by=["instrument", "crncy_code"],
            direction="backward",
        )

    panel.loc[panel["dps_ttm"] <= 0, "dps_ttm"] = float("nan")

    # ------------------------------------------------------------------
    # EPS_TTM / OCF_TTM_PS：按实际可得日期对齐，使用观察日当时可得的最新版本
    # TTM = 当前累计值 + 上年年报累计值 - 上年同期累计值
    # ------------------------------------------------------------------
    fin["s_fa_eps_basic"] = pd.to_numeric(fin["s_fa_eps_basic"], errors="coerce")
    fin["s_fa_ocfps"] = pd.to_numeric(fin["s_fa_ocfps"], errors="coerce")
    fin["crncy_code"] = (
        fin["crncy_code"]
        .astype(str)
        .str.strip()
        .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA})
    )
    fin = fin.dropna(
        subset=["s_info_windcode", "report_period", "crncy_code"]
    ).copy()

    if fin.empty:
        panel["eps_ttm"] = float("nan")
        panel["ocf_ttm"] = float("nan")
    else:
        fin["instrument"] = fin["s_info_windcode"].astype(str)
        # 实际可得日期：优先使用 opdate（修订/更新日期），缺失时回退 ann_dt
        fin["avail_date"] = fin[["ann_dt", "opdate"]].max(axis=1)
        fin = fin.dropna(subset=["avail_date"]).copy()

        fin = fin[
            [
                "instrument",
                "crncy_code",
                "report_period",
                "avail_date",
                "s_fa_eps_basic",
                "s_fa_ocfps",
            ]
        ].rename(columns={"s_fa_eps_basic": "eps", "s_fa_ocfps": "ocf"})

        # 同一证券、币种、报告期、实际可得日期只保留一个版本
        fin = fin.sort_values(
            ["instrument", "crncy_code", "report_period", "avail_date", "eps", "ocf"],
            na_position="last",
        ).drop_duplicates(
            subset=["instrument", "crncy_code", "report_period", "avail_date"],
            keep="last",
        )

        # 每个报告期首次可得的日期
        avail = (
            fin.groupby(["instrument", "crncy_code", "report_period"], as_index=False)[
                "avail_date"
            ]
            .min()
            .rename(columns={"avail_date": "first_avail"})
        )

        # 按首次可得日期计算截至该日已公告的最大报告期
        avail_daily = (
            avail.groupby(["instrument", "crncy_code", "first_avail"], as_index=False)[
                "report_period"
            ]
            .max()
            .sort_values(["instrument", "crncy_code", "first_avail"])
        )
        avail_daily["report_period_int"] = avail_daily["report_period"].astype("int64")
        avail_daily["latest_report_period_int"] = avail_daily.groupby(
            ["instrument", "crncy_code"]
        )["report_period_int"].cummax()
        avail_daily["latest_report_period"] = pd.to_datetime(
            avail_daily["latest_report_period_int"]
        )
        avail_daily = avail_daily[
            ["instrument", "crncy_code", "first_avail", "latest_report_period"]
        ].copy()

        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument", "crncy_code"]),
            avail_daily.sort_values(["first_avail", "instrument", "crncy_code"]),
            left_on="date",
            right_on="first_avail",
            by=["instrument", "crncy_code"],
            direction="backward",
        )

        panel_fin = panel[panel["latest_report_period"].notna()].copy()
        panel_fin = panel_fin.rename(columns={"latest_report_period": "report_period"})

        if panel_fin.empty:
            panel["eps_ttm"] = float("nan")
            panel["ocf_ttm"] = float("nan")
        else:
            # 当前报告期的最新可得版本
            merged_cur = pd.merge_asof(
                panel_fin.sort_values(
                    ["date", "instrument", "crncy_code", "report_period"]
                ),
                fin.sort_values(
                    ["avail_date", "instrument", "crncy_code", "report_period"]
                ),
                left_on="date",
                right_on="avail_date",
                by=["instrument", "crncy_code", "report_period"],
                direction="backward",
            )

            merged_cur["prior_annual_period"] = pd.to_datetime(
                (merged_cur["report_period"].dt.year - 1).astype(str) + "-12-31"
            )
            merged_cur["prior_same_period"] = merged_cur["report_period"] - pd.DateOffset(
                years=1
            )

            # 上年年报累计值
            fin_annual = fin.rename(
                columns={
                    "report_period": "prior_annual_period",
                    "avail_date": "avail_date_annual",
                    "eps": "eps_annual",
                    "ocf": "ocf_annual",
                }
            )
            merged_annual = pd.merge_asof(
                merged_cur.sort_values(
                    ["date", "instrument", "crncy_code", "prior_annual_period"]
                ),
                fin_annual.sort_values(
                    [
                        "avail_date_annual",
                        "instrument",
                        "crncy_code",
                        "prior_annual_period",
                    ]
                ),
                left_on="date",
                right_on="avail_date_annual",
                by=["instrument", "crncy_code", "prior_annual_period"],
                direction="backward",
            )

            # 上年同期累计值
            fin_same = fin.rename(
                columns={
                    "report_period": "prior_same_period",
                    "avail_date": "avail_date_same",
                    "eps": "eps_same",
                    "ocf": "ocf_same",
                }
            )
            merged_same = pd.merge_asof(
                merged_annual.sort_values(
                    ["date", "instrument", "crncy_code", "prior_same_period"]
                ),
                fin_same.sort_values(
                    [
                        "avail_date_same",
                        "instrument",
                        "crncy_code",
                        "prior_same_period",
                    ]
                ),
                left_on="date",
                right_on="avail_date_same",
                by=["instrument", "crncy_code", "prior_same_period"],
                direction="backward",
            )

            merged_same["eps_ttm"] = (
                merged_same["eps"]
                + merged_same["eps_annual"]
                - merged_same["eps_same"]
            )
            merged_same["ocf_ttm"] = (
                merged_same["ocf"]
                + merged_same["ocf_annual"]
                - merged_same["ocf_same"]
            )

            panel_fin = merged_same[["row_id", "eps_ttm", "ocf_ttm"]].copy()
            panel = panel.merge(panel_fin, on="row_id", how="left")

            if "eps_ttm" not in panel.columns:
                panel["eps_ttm"] = float("nan")
            if "ocf_ttm" not in panel.columns:
                panel["ocf_ttm"] = float("nan")

    # ------------------------------------------------------------------
    # 因子计算
    # ------------------------------------------------------------------
    panel["close"] = pd.to_numeric(panel["close"], errors="coerce")
    panel["dps_ttm"] = pd.to_numeric(panel["dps_ttm"], errors="coerce")
    panel["eps_ttm"] = pd.to_numeric(panel["eps_ttm"], errors="coerce")
    panel["ocf_ttm"] = pd.to_numeric(panel["ocf_ttm"], errors="coerce")

    panel.loc[panel["close"] <= 0, "close"] = float("nan")
    panel.loc[panel["dps_ttm"] <= 0, "dps_ttm"] = float("nan")

    ocf_ratio = panel["ocf_ttm"] / panel["dps_ttm"]
    eps_ratio = panel["eps_ttm"] / panel["dps_ttm"]

    # MAX(0, MIN(1, x)) 等价于将 x 截断到 [0, 1]
    ocf_cap = ocf_ratio.clip(lower=0, upper=1)
    eps_cap = eps_ratio.clip(lower=0, upper=1)

    panel["factor"] = (panel["dps_ttm"] / panel["close"]) * ocf_cap * eps_cap
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result[result["date"] >= pd.Timestamp("2020-01-01")].copy()
    result = result[result["date"].isin(trade_days)].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    result = result.drop_duplicates(subset=["date", "instrument"], keep="last")
    result["factor"] = pd.to_numeric(result["factor"], errors="coerce")

    return result
