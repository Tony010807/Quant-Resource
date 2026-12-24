# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文目标PB 0.80x和目标价7.16元属于分析师主观常数，不作为通用参数；仅保留相对同业PB折价与资产质量支撑估值修复的机制。
# 假设/待确认：直接使用Wind日行情估值表提供的日频PB，替代由收盘价/每股净资产自行计算PB，以解决上一方案中BVPS字段和表映射的SQL预检问题；该替代保持PB估值口径不变。
# 假设/待确认：ROE作为原文资产质量/盈利稳健性的通用代理，按最新已披露报告期和公告日可得版本对齐；金融与非金融行业会计口径差异可能影响可比性。
# 假设/待确认：行业分组采用申万行业分类，要求当日同行业至少5只有效PB和5只有效ROE，否则该股相对中位数缺失；行业仅作为可比基准，不用于限定股票池。
# 假设/待确认：PB<=0无经济意义，按缺失处理；ROE缺失或行业分类缺失时因子缺失，不虚构数据。
# 假设/待确认：相对PB折价可能反映资产质量恶化或盈利下行，ROE条件仅部分缓解价值陷阱风险，未完全消除。

import pandas as pd


def compute_RelativePBValuation(df):
    """
    计算 RelativePBValuation 因子。

    因子公式：
        (CS_MEDIAN_POS(PB, INDUSTRY_CODE) / PB)
        * (ROE >= CS_MEDIAN(ROE, INDUSTRY_CODE))
        * (PB > 0)

    说明：
    - PB 为个股当日市净率，PB<=0 按缺失处理。
    - ROE 为观察日已披露的最新报告期净资产收益率，按公告日可得版本对齐。
    - INDUSTRY_CODE 为观察日有效的申万行业分类。
    - CS_MEDIAN_POS 按交易日和行业分组，仅纳入 PB>0 的个股，计算 PB 中位数，
      min_periods=5，组内有效值不足 5 只时结果为缺失。
    - CS_MEDIAN 按交易日和行业分组，计算 ROE 中位数，min_periods=5，
      组内有效值不足 5 只时结果为缺失。
    - PB<=0、ROE 缺失或行业分类缺失时因子缺失，不虚构数值。
    - 输出为 2020-01-01 起 A 股交易日日频数据，每个交易日和证券最多一行。

    参数：
        df: dict，键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回：
        DataFrame，恰好包含 date、instrument、factor 三列。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": ["s_info_windcode", "trade_dt", "s_val_pb_new"],
        "AShareFinancialIndicator": ["s_info_windcode", "report_period", "ann_dt", "opdate", "s_fa_roe"],
        "AShareSWIndustriesClass": ["s_info_windcode", "sw_ind_code", "entry_dt", "remove_dt", "cur_sign"],
        "AShareCalendar": ["trade_days"],
    }

    # 检查表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 使用独立工作表创建中间列，保持传入数据不变
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    pb_raw = df["AShareEODDerivativeIndicator"][required_columns["AShareEODDerivativeIndicator"]].copy()
    fin_raw = df["AShareFinancialIndicator"][required_columns["AShareFinancialIndicator"]].copy()
    ind_raw = df["AShareSWIndustriesClass"][required_columns["AShareSWIndustriesClass"]].copy()

    # 日期解析
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    pb_raw["trade_dt"] = pd.to_datetime(pb_raw["trade_dt"], errors="coerce")
    fin_raw["report_period"] = pd.to_datetime(fin_raw["report_period"], errors="coerce")
    fin_raw["ann_dt"] = pd.to_datetime(fin_raw["ann_dt"], errors="coerce")
    ind_raw["entry_dt"] = pd.to_datetime(ind_raw["entry_dt"], errors="coerce")
    ind_raw["remove_dt"] = pd.to_datetime(ind_raw["remove_dt"], errors="coerce")

    # 交易日序列：仅保留 2020-01-01 起的 A 股交易日
    trade_days = cal["trade_days"].dropna().drop_duplicates().sort_values()
    trade_days = trade_days[trade_days >= pd.Timestamp("2020-01-01")]
    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # PB 日频面板
    pb = pb_raw.dropna(subset=["s_info_windcode", "trade_dt"]).copy()
    pb["s_val_pb_new"] = pd.to_numeric(pb["s_val_pb_new"], errors="coerce")
    pb = pb.rename(columns={"s_info_windcode": "instrument", "trade_dt": "date", "s_val_pb_new": "PB"})
    pb = pb[pb["date"].isin(trade_days)].copy()

    # 保证每个交易日和证券最多一行；排序后确定性去重
    pb = pb.sort_values(["date", "instrument", "PB"], kind="mergesort").drop_duplicates(
        subset=["date", "instrument"], keep="first"
    )
    # PB<=0 无经济意义，按缺失处理
    pb["PB"] = pb["PB"].where(pb["PB"] > 0, float("nan"))

    panel = pb[["date", "instrument", "PB"]].copy().reset_index(drop=True)
    panel["_row_id"] = panel.index
    if panel.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ROE 对齐：取观察日已披露的最新报告期，并取该报告期在观察日当时可得的版本
    fin = fin_raw.dropna(subset=["s_info_windcode", "report_period", "ann_dt"]).copy()
    fin["s_fa_roe"] = pd.to_numeric(fin["s_fa_roe"], errors="coerce")
    fin = fin.rename(columns={"s_info_windcode": "instrument", "s_fa_roe": "ROE"})
    fin = fin[["instrument", "report_period", "ann_dt", "ROE"]]
    # 同一证券、报告期、公告日若有多行，排序后确定性保留一行
    fin = fin.sort_values(["instrument", "report_period", "ann_dt", "ROE"], kind="mergesort").drop_duplicates(
        subset=["instrument", "report_period", "ann_dt"], keep="first"
    )

    if fin.empty:
        panel["ROE"] = float("nan")
    else:
        # 计算每个公告日时已披露的最新报告期
        fin_sorted = fin.sort_values(["instrument", "ann_dt", "report_period"], kind="mergesort").copy()
        fin_sorted["_report_period_int"] = (
            fin_sorted["report_period"].dt.year * 10000
            + fin_sorted["report_period"].dt.month * 100
            + fin_sorted["report_period"].dt.day
        )
        fin_sorted["_selected_int"] = fin_sorted.groupby("instrument")["_report_period_int"].cummax()
        fin_avail = fin_sorted.groupby(["instrument", "ann_dt"], as_index=False)["_selected_int"].max()
        fin_avail["selected_report_period"] = pd.to_datetime(
            fin_avail["_selected_int"].astype(str), format="%Y%m%d", errors="coerce"
        )
        fin_avail = fin_avail.sort_values(["ann_dt", "instrument"], kind="mergesort")

        # 先对齐到每个观察日当时已披露的最新报告期；无历史公告的股票保留 NaN
        panel_sorted = panel.sort_values(["date", "instrument"], kind="mergesort").copy()
        panel_sorted = pd.merge_asof(
            panel_sorted,
            fin_avail[["ann_dt", "instrument", "selected_report_period"]],
            left_on="date",
            right_on="ann_dt",
            by="instrument",
            direction="backward",
        )
        panel_sorted = panel_sorted[["date", "instrument", "PB", "_row_id", "selected_report_period"]]

        # 对已选出的报告期，再按公告日取观察日当时可得的最新版本
        fin_versions = fin.rename(columns={"report_period": "selected_report_period"}).copy()
        fin_versions = fin_versions.sort_values(
            ["ann_dt", "instrument", "selected_report_period"], kind="mergesort"
        )
        roe_subset = panel_sorted[panel_sorted["selected_report_period"].notna()].copy()
        if roe_subset.empty:
            panel_sorted["ROE"] = float("nan")
        else:
            roe_subset = roe_subset.sort_values(
                ["date", "instrument", "selected_report_period"], kind="mergesort"
            )
            roe_subset = pd.merge_asof(
                roe_subset,
                fin_versions[["ann_dt", "instrument", "selected_report_period", "ROE"]],
                left_on="date",
                right_on="ann_dt",
                by=["instrument", "selected_report_period"],
                direction="backward",
            )
            roe_map = roe_subset[["_row_id", "ROE"]].drop_duplicates(subset=["_row_id"], keep="first")
            panel_sorted = panel_sorted.merge(roe_map, on="_row_id", how="left")
            if "ROE" not in panel_sorted.columns:
                panel_sorted["ROE"] = float("nan")

        panel = panel_sorted.sort_values("_row_id").reset_index(drop=True)
        panel = panel[["date", "instrument", "PB", "_row_id", "ROE"]]

    # 行业分类对齐：取观察日有效的申万行业分类
    ind = ind_raw.dropna(subset=["s_info_windcode", "sw_ind_code", "entry_dt"]).copy()
    ind = ind.rename(columns={"s_info_windcode": "instrument", "sw_ind_code": "INDUSTRY_CODE"})
    ind["INDUSTRY_CODE"] = ind["INDUSTRY_CODE"].replace("", float("nan"))
    ind = ind[["instrument", "INDUSTRY_CODE", "entry_dt", "remove_dt"]]
    # 同一证券、生效日若有多行，排序后确定性保留一行
    ind = ind.sort_values(
        ["entry_dt", "instrument", "remove_dt", "INDUSTRY_CODE"], kind="mergesort"
    ).drop_duplicates(subset=["instrument", "entry_dt"], keep="first")
    ind = ind.sort_values(["entry_dt", "instrument"], kind="mergesort")

    if ind.empty:
        panel_ind = panel.copy()
        panel_ind["INDUSTRY_CODE"] = float("nan")
    else:
        panel_ind = panel.sort_values(["date", "instrument"], kind="mergesort").copy()
        panel_ind = pd.merge_asof(
            panel_ind,
            ind[["entry_dt", "instrument", "INDUSTRY_CODE", "remove_dt"]],
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
        )
        # 区间有效性：remove_dt 为空或观察日早于 remove_dt
        valid_ind = panel_ind["remove_dt"].isna() | (panel_ind["date"] < panel_ind["remove_dt"])
        panel_ind.loc[~valid_ind, "INDUSTRY_CODE"] = float("nan")
        panel_ind = panel_ind[["date", "instrument", "PB", "_row_id", "ROE", "INDUSTRY_CODE"]]

    # 确保每个交易日和证券最多一行
    panel_ind = panel_ind.drop_duplicates(subset=["date", "instrument"], keep="first").reset_index(drop=True)

    # 计算同行业正 PB 中位数：仅 PB>0 参与，min_periods=5，结果广播到组内所有股票
    panel_ind["_PB_valid"] = panel_ind["PB"].where(panel_ind["PB"] > 0, float("nan"))
    grouped_pb = panel_ind.groupby(["date", "INDUSTRY_CODE"], dropna=True)["_PB_valid"]
    count_pb = grouped_pb.transform("count")
    median_pb = grouped_pb.transform("median")
    median_pb = median_pb.where(count_pb >= 5)

    # 计算同行业 ROE 中位数：缺失不参与，min_periods=5，结果广播到组内所有股票
    grouped_roe = panel_ind.groupby(["date", "INDUSTRY_CODE"], dropna=True)["ROE"]
    count_roe = grouped_roe.transform("count")
    median_roe = grouped_roe.transform("median")
    median_roe = median_roe.where(count_roe >= 5)

    # 相对折价倍数
    discount = median_pb / panel_ind["PB"]

    # 质量条件：ROE 不低于同行业中位数；ROE 或中位数缺失时保持缺失
    quality = pd.Series(float("nan"), index=panel_ind.index)
    valid_quality = panel_ind["ROE"].notna() & median_roe.notna()
    quality.loc[valid_quality] = (
        panel_ind.loc[valid_quality, "ROE"] >= median_roe.loc[valid_quality]
    ).astype(float)

    # 因子值；PB<=0 已按缺失处理，最终仅对 PB>0 的有效观测保留计算结果
    factor = discount * quality
    factor = factor.where(panel_ind["PB"] > 0, float("nan"))
    factor = factor.replace([float("inf"), float("-inf")], float("nan"))

    # 输出日频数据
    out = panel_ind[["date", "instrument"]].copy()
    out["factor"] = factor
    out = out.drop_duplicates(subset=["date", "instrument"], keep="first")
    out = out.sort_values(["date", "instrument"], kind="mergesort").reset_index(drop=True)
    out = out[["date", "instrument", "factor"]]
    return out
