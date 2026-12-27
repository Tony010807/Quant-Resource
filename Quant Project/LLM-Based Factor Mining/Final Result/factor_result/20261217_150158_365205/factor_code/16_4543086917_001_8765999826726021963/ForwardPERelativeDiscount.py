# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：前瞻EPS采用观察日已发布的最新一致预期，按公告/发布时点对齐；未覆盖则缺失。
# 假设/待确认：行业可比组采用申万行业分类，要求同日同行业至少5个有效正PE样本，否则缺失；这是对原文可比公司组的可复现代理。
# 假设/待确认：剔除EPS<=0或价格<=0的样本；不剔除亏损但无PE的股票，直接缺失。
# 假设/待确认：不包含交易成本、停牌等执行限制；缺失值不填充。
# 假设/待确认：2020-01-01前数据不读取，窗口不足保留缺失。
# 假设/待确认：相对估值折价可能反映价值陷阱或行业估值中枢变化，未额外控制；信号仅作横截面排序。

import pandas as pd


def compute_ForwardPERelativeDiscount(df):
    """
    计算 ForwardPERelativeDiscount 因子。

    公式：
        INDUSTRY_MEDIAN(CLOSE_PRICE / EPS_FORECAST_FY1, SW_INDUSTRY_CODE)
        / (CLOSE_PRICE / EPS_FORECAST_FY1) - 1

    其中：
        - 前瞻 PE = 收盘价 / 未来第一个财年一致预期 EPS；
        - 未来第一个财年按 est_report_dt > est_dt 中最小 est_report_dt 确定；
        - 行业中位数按同一交易日、同一申万行业分组计算；
        - 仅当收盘价 > 0、EPS_FY1 > 0 且行业非空时，该股票才进入行业有效样本；
        - 行业有效样本数至少为 5，否则行业中位数缺失；
        - 缺失值不填充，非有限值转为 NaN。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应表的 DataFrame。

    返回
    -------
    pandas.DataFrame
        包含 date、instrument、factor 三列，日频，2020-01-01 起。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_close"],
        "AShareConsensusData": [
            "s_info_windcode",
            "est_dt",
            "est_report_dt",
            "eps_avg",
            "s_est_yeartype",
        ],
        "AShareSWIndustriesClass": [
            "s_info_windcode",
            "sw_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 复制数据，避免修改原始输入
    eod = df["AShareEODPrices"].copy()
    cons = df["AShareConsensusData"].copy()
    ind = df["AShareSWIndustriesClass"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期与数值类型转换
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce")
    eod["s_dq_close"] = pd.to_numeric(eod["s_dq_close"], errors="coerce")

    cons["est_dt"] = pd.to_datetime(cons["est_dt"], errors="coerce")
    cons["est_report_dt"] = pd.to_datetime(cons["est_report_dt"], errors="coerce")
    cons["eps_avg"] = pd.to_numeric(cons["eps_avg"], errors="coerce")

    ind["entry_dt"] = pd.to_datetime(ind["entry_dt"], errors="coerce")
    ind["remove_dt"] = pd.to_datetime(ind["remove_dt"], errors="coerce")

    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")

    start_date = pd.Timestamp("2020-01-01")

    # 仅保留 2020-01-01 及以后的收盘价数据
    eod = eod.dropna(subset=["trade_dt", "s_info_windcode"])
    eod = eod[eod["trade_dt"] >= start_date]
    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    end_date = eod["trade_dt"].max()

    # 建立交易日序列
    trade_days = cal["trade_days"].dropna()
    trade_days = (
        trade_days[(trade_days >= start_date) & (trade_days <= end_date)]
        .drop_duplicates()
        .sort_values()
    )
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 证券范围：2020-01-01 及以后在 EOD 中出现过的所有证券
    instruments = pd.Index(eod["s_info_windcode"].dropna().unique()).sort_values()
    if instruments.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 构建日频面板
    panel = pd.MultiIndex.from_product(
        [trade_days, instruments], names=["date", "instrument"]
    ).to_frame(index=False)

    # 合并收盘价
    eod_sel = eod[["s_info_windcode", "trade_dt", "s_dq_close"]].rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_close": "close",
        }
    )
    eod_sel = (
        eod_sel.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"], keep="last")
    )
    panel = panel.merge(eod_sel, on=["date", "instrument"], how="left")

    # 处理一致预期数据：先按 est_dt 过滤 2020-01-01 之前的数据
    cons = cons.dropna(subset=["s_info_windcode", "est_dt", "est_report_dt"])
    cons = cons[cons["est_dt"] >= start_date].copy()

    # 未来第一个财年：est_report_dt > est_dt 中最小 est_report_dt
    cons_fy1 = cons[cons["est_report_dt"] > cons["est_dt"]].copy()
    if not cons_fy1.empty:
        cons_fy1 = cons_fy1.sort_values(
            ["instrument" if "instrument" in cons_fy1.columns else "s_info_windcode",
             "est_dt",
             "est_report_dt"]
        )
        # 使用显式列名排序，避免依赖原始行顺序
        cons_fy1 = cons_fy1.sort_values(
            ["s_info_windcode", "est_dt", "est_report_dt"]
        ).drop_duplicates(
            subset=["s_info_windcode", "est_dt"], keep="first"
        )

        # 选取 FY1 后再处理 eps_avg 缺失或非正，不能用后续财年替代
        cons_fy1["eps_fy1"] = cons_fy1["eps_avg"].where(cons_fy1["eps_avg"] > 0)

        cons_fy1 = cons_fy1.rename(
            columns={
                "s_info_windcode": "instrument",
                "est_dt": "avail_date",
            }
        )
        cons_fy1 = cons_fy1[["instrument", "avail_date", "eps_fy1"]]
        cons_fy1 = cons_fy1.sort_values(["avail_date", "instrument"])

        # 按观察日对齐最新一致预期快照
        panel = panel.sort_values(["date", "instrument"])
        panel = pd.merge_asof(
            panel,
            cons_fy1,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )
    else:
        panel["eps_fy1"] = float("nan")

    # 处理申万行业分类：保留 sw_ind_code 缺失的记录参与 asof，
    # 合并后若最新生效记录代码缺失，则信号缺失，不回退到更早分类。
    ind = ind.dropna(subset=["s_info_windcode", "entry_dt"]).copy()
    if not ind.empty:
        ind_sel = ind.rename(
            columns={
                "s_info_windcode": "instrument",
                "entry_dt": "ind_entry_dt",
                "remove_dt": "ind_remove_dt",
            }
        )
        ind_sel = ind_sel[
            ["instrument", "ind_entry_dt", "ind_remove_dt", "sw_ind_code"]
        ]
        ind_sel = ind_sel.sort_values(
            ["ind_entry_dt", "instrument", "sw_ind_code"],
            na_position="last",
        )

        panel = panel.sort_values(["date", "instrument"])
        panel = pd.merge_asof(
            panel,
            ind_sel,
            left_on="date",
            right_on="ind_entry_dt",
            by="instrument",
            direction="backward",
        )

        # 若 remove_dt 不为空且观察日 >= remove_dt，则行业分类失效
        mask_removed = panel["ind_remove_dt"].notna() & (
            panel["date"] >= panel["ind_remove_dt"]
        )
        panel.loc[mask_removed, "sw_ind_code"] = pd.NA
    else:
        panel["sw_ind_code"] = pd.NA

    # 计算前瞻 PE
    panel["pe"] = float("nan")
    valid_pe = (
        panel["close"].gt(0)
        & panel["eps_fy1"].gt(0)
        & panel["sw_ind_code"].notna()
    )
    panel.loc[valid_pe, "pe"] = (
        panel.loc[valid_pe, "close"] / panel.loc[valid_pe, "eps_fy1"]
    )

    # 按交易日和申万行业计算中位数，min_periods=5
    panel["industry_median_pe"] = panel.groupby(
        ["date", "sw_ind_code"]
    )["pe"].transform("median")
    panel["industry_count"] = panel.groupby(
        ["date", "sw_ind_code"]
    )["pe"].transform("count")
    panel.loc[panel["industry_count"] < 5, "industry_median_pe"] = float("nan")

    # 计算因子
    panel["factor"] = panel["industry_median_pe"] / panel["pe"] - 1
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 输出
    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
