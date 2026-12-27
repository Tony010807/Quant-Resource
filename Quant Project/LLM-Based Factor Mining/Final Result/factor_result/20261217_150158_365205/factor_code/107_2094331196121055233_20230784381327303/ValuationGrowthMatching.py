# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：P/B采用当日日行情估值字段，不使用未来修正值。
# 假设/待确认：预期净利润增速采用最新可得一致预期，仅保留正增长样本；非正或缺失时因子缺失。
# 假设/待确认：该因子不控制行业估值中枢漂移，仅按P/B与预期增速的匹配度进行截面比较。
# 假设/待确认：若一致预期数据不可得，则该股票当日因子缺失，不进行插值或填充。

import pandas as pd


def compute_ValuationGrowthMatching(df):
    """
    计算估值成长匹配因子 ValuationGrowthMatching。

    因子公式：
        factor = safe_divide(DAILY_PB, EXPECTED_NET_PROFIT_GROWTH)

    其中：
        DAILY_PB：个股当日市净率，取同一交易日日频估值字段；
        EXPECTED_NET_PROFIT_GROWTH：观察日之前最近可得的一致预期净利润同比增速。
        同比增速按同一证券、同一公告时点、同一一致预期周期与年度口径，
        用最近未来预测报告期净利润相对其上年同期净利润计算；
        上年同期净利润必须大于 0，否则增速缺失。
        仅当预期增速大于 0 且非缺失时，因子 = DAILY_PB / EXPECTED_NET_PROFIT_GROWTH；
        否则因子为缺失。

    返回：
        日频 DataFrame，恰好包含 date、instrument、factor 三列。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pb_new",
        ],
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "consen_data_cycle_typ",
            "s_est_yeartype",
            "net_profit_avg",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"输入表 {table} 缺少列: {missing}")

    def empty_result():
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "instrument": pd.Series(dtype="object"),
                "factor": pd.Series(dtype="float64"),
            }
        )

    # 交易日历：仅使用 2020-01-01 起的 A 股交易日
    cal = df["AShareCalendar"].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= pd.Timestamp("2020-01-01")]
    trade_days = (
        cal["trade_days"]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_result()

    # 日频市净率
    eod = df["AShareEODDerivativeIndicator"].copy()
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["s_val_pb_new"] = pd.to_numeric(eod["s_val_pb_new"], errors="coerce")
    eod = eod.dropna(subset=["trade_dt", "s_info_windcode"])
    eod = eod[eod["trade_dt"] >= pd.Timestamp("2020-01-01")]
    eod = eod[eod["trade_dt"].isin(trade_days)]
    eod["s_info_windcode"] = eod["s_info_windcode"].astype(str)
    eod["s_val_pb_new"] = eod["s_val_pb_new"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 同一交易日同一证券只保留一行；先按确定性顺序排序，再取非空优先的一行
    eod = eod.sort_values(
        ["trade_dt", "s_info_windcode", "s_val_pb_new"],
        na_position="last",
    )
    eod = eod.drop_duplicates(
        subset=["trade_dt", "s_info_windcode"], keep="first"
    )

    panel = eod.rename(
        columns={
            "trade_dt": "date",
            "s_info_windcode": "instrument",
            "s_val_pb_new": "DAILY_PB",
        }
    )[["date", "instrument", "DAILY_PB"]].copy()

    if panel.empty:
        return empty_result()

    # 一致预期数据
    cons = df["AShareConsensusData"].copy()
    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce")
    cons["est_report_dt"] = pd.to_datetime(
        cons["est_report_dt"], errors="coerce"
    )
    cons["net_profit_avg"] = pd.to_numeric(
        cons["net_profit_avg"], errors="coerce"
    )
    cons = cons.dropna(subset=["s_info_windcode", "est_dt", "est_report_dt"])
    cons = cons[cons["est_dt"] >= pd.Timestamp("2020-01-01")]
    cons["s_info_windcode"] = cons["s_info_windcode"].astype(str)
    cons["net_profit_avg"] = cons["net_profit_avg"].replace(
        [float("inf"), float("-inf")], float("nan")
    )
    cons["consen_data_cycle_typ"] = (
        cons["consen_data_cycle_typ"].astype("string").fillna("__NA__")
    )
    cons["s_est_yeartype"] = (
        cons["s_est_yeartype"].astype("string").fillna("__NA__")
    )

    # 同一证券、公告日、预测报告期、周期口径、年度类型去重
    cons = cons.sort_values(
        [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "consen_data_cycle_typ",
            "s_est_yeartype",
            "net_profit_avg",
        ],
        na_position="last",
    )
    cons = cons.drop_duplicates(
        subset=[
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "consen_data_cycle_typ",
            "s_est_yeartype",
        ],
        keep="first",
    )

    if cons.empty:
        merged = panel.copy()
        merged["EXPECTED_NET_PROFIT_GROWTH"] = float("nan")
    else:
        # 当前预测报告期：同一证券、公告时点、周期口径、年度类型下，
        # 选择不早于公告日的最早预测报告期。
        cons_future = cons[cons["est_report_dt"] >= cons["est_dt"]].copy()
        cons_future = cons_future.sort_values(
            [
                "s_info_windcode",
                "est_dt",
                "consen_data_cycle_typ",
                "s_est_yeartype",
                "est_report_dt",
                "net_profit_avg",
            ],
            na_position="last",
        )
        curr = cons_future.drop_duplicates(
            subset=[
                "s_info_windcode",
                "est_dt",
                "consen_data_cycle_typ",
                "s_est_yeartype",
            ],
            keep="first",
        ).copy()

        # 上年同期净利润：同一证券、公告时点、周期口径、年度类型下，
        # 精确匹配 prev_report_dt = est_report_dt - 1 年。
        prev = cons[
            [
                "s_info_windcode",
                "est_dt",
                "est_report_dt",
                "consen_data_cycle_typ",
                "s_est_yeartype",
                "net_profit_avg",
            ]
        ].copy()
        prev = prev.rename(
            columns={
                "est_report_dt": "prev_report_dt",
                "net_profit_avg": "prev_net_profit",
            }
        )
        prev = prev.sort_values(
            [
                "s_info_windcode",
                "est_dt",
                "consen_data_cycle_typ",
                "s_est_yeartype",
                "prev_report_dt",
                "prev_net_profit",
            ],
            na_position="last",
        )
        prev = prev.drop_duplicates(
            subset=[
                "s_info_windcode",
                "est_dt",
                "consen_data_cycle_typ",
                "s_est_yeartype",
                "prev_report_dt",
            ],
            keep="first",
        )

        curr["prev_report_dt"] = curr["est_report_dt"] - pd.DateOffset(years=1)
        curr = curr.merge(
            prev,
            on=[
                "s_info_windcode",
                "est_dt",
                "consen_data_cycle_typ",
                "s_est_yeartype",
                "prev_report_dt",
            ],
            how="left",
        )

        curr["EXPECTED_NET_PROFIT_GROWTH"] = (
            (curr["net_profit_avg"] - curr["prev_net_profit"])
            / curr["prev_net_profit"]
        )
        curr.loc[
            curr["prev_net_profit"].isna()
            | (curr["prev_net_profit"] <= 0)
            | curr["net_profit_avg"].isna(),
            "EXPECTED_NET_PROFIT_GROWTH",
        ] = float("nan")
        curr["EXPECTED_NET_PROFIT_GROWTH"] = curr[
            "EXPECTED_NET_PROFIT_GROWTH"
        ].replace([float("inf"), float("-inf")], float("nan"))

        # 只在能够形成有效预期增速的记录上推进最新版本；
        # 同一公告时点若存在多个口径，选择预测报告期最早、口径字符串排序靠前者。
        curr_valid = curr[
            curr["EXPECTED_NET_PROFIT_GROWTH"].notna()
        ].copy()
        if curr_valid.empty:
            merged = panel.copy()
            merged["EXPECTED_NET_PROFIT_GROWTH"] = float("nan")
        else:
            curr_valid = curr_valid.sort_values(
                [
                    "s_info_windcode",
                    "est_dt",
                    "est_report_dt",
                    "consen_data_cycle_typ",
                    "s_est_yeartype",
                ]
            )
            curr_valid = curr_valid.drop_duplicates(
                subset=["s_info_windcode", "est_dt"], keep="first"
            )

            # 公告可得日：严格晚于 est_dt 的第一个交易日
            est_dates = (
                curr_valid[["est_dt"]]
                .drop_duplicates()
                .sort_values("est_dt")
            )
            cal_for_match = (
                trade_days.rename("trade_days")
                .to_frame()
                .sort_values("trade_days")
            )
            avail_map = pd.merge_asof(
                est_dates,
                cal_for_match,
                left_on="est_dt",
                right_on="trade_days",
                direction="forward",
                allow_exact_matches=False,
            )
            avail_map = avail_map.rename(columns={"trade_days": "avail_date"})
            curr_valid = curr_valid.merge(
                avail_map, on="est_dt", how="left"
            )
            curr_valid = curr_valid.dropna(subset=["avail_date"])

            if curr_valid.empty:
                merged = panel.copy()
                merged["EXPECTED_NET_PROFIT_GROWTH"] = float("nan")
            else:
                # 同一证券同一可得日若对应多个公告版本，只保留最新公告版本
                events = curr_valid[
                    [
                        "s_info_windcode",
                        "est_dt",
                        "avail_date",
                        "EXPECTED_NET_PROFIT_GROWTH",
                    ]
                ].copy()
                events = events.sort_values(
                    ["s_info_windcode", "avail_date", "est_dt"]
                )
                events = events.drop_duplicates(
                    subset=["s_info_windcode", "avail_date"], keep="last"
                )
                events = events.rename(
                    columns={"s_info_windcode": "instrument"}
                )
                events["instrument"] = events["instrument"].astype(str)

                panel_sorted = panel.sort_values(["date", "instrument"])
                events_sorted = events.sort_values(
                    ["avail_date", "instrument"]
                )

                merged = pd.merge_asof(
                    panel_sorted,
                    events_sorted[
                        [
                            "avail_date",
                            "instrument",
                            "EXPECTED_NET_PROFIT_GROWTH",
                        ]
                    ],
                    left_on="date",
                    right_on="avail_date",
                    by="instrument",
                    direction="backward",
                )

    # safe_divide(DAILY_PB, EXPECTED_NET_PROFIT_GROWTH)
    denom = merged["EXPECTED_NET_PROFIT_GROWTH"]
    valid = (
        merged["DAILY_PB"].notna()
        & denom.notna()
        & (denom > 0)
    )

    merged["factor"] = float("nan")
    merged.loc[valid, "factor"] = (
        merged.loc[valid, "DAILY_PB"] / denom.loc[valid]
    )
    merged["factor"] = merged["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = merged[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
