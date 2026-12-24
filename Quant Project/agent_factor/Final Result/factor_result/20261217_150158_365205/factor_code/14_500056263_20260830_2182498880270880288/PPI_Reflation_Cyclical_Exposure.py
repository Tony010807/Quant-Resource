# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：Wind未提供日频生意社BPI同比或PPI同比字段，因此用上游资源行业股票等权日收益构造商品周期篮子，以252日累计收益作为再通胀水平的高频代理；该代理反映商品周期权益价格而非商品期货价格。
# 假设/待确认：个股对商品周期篮子的60日滚动beta作为周期品收入敞口的代理；beta越高，盈利和股价对PPI/商品价格冲击越敏感。
# 假设/待确认：行业分类仅用于构造共同冲击基准，不用于筛选股票；所有具备日频收益和行业分类的股票均按自身beta计算。
# 假设/待确认：20日zscore用于标准化近期再通胀水平，60日beta用于估计敞口；窗口和min_periods为研究约定。
# 假设/待确认：若个股日收益或行业分类缺失，或篮子股票数不足5只，或窗口不足，则该股票当日不参与排序。
# 假设/待确认：信号在t日收盘后计算，t+1交易日使用；不使用未来数据。
# 假设/待确认：2020-01-01前原始记录不读取，窗口或基期不足时保留缺失。

import pandas as pd


def compute_PPI_Reflation_Cyclical_Exposure(df):
    """
    计算 PPI 再通胀周期敞口因子。

    因子口径：
        - 商品周期篮子收益：每个交易日对申万一级行业名称为
          石油石化、煤炭、有色金属、钢铁、基础化工、建筑材料的股票，
          使用其 S_DQ_PCTCHANGE 做等权平均，并剔除当前股票自身；
          剔除后当日可用股票数少于 5 只时返回缺失。
        - 再通胀水平：对每只股票对应的商品周期篮子收益做 252 日累计，
          min_periods=200。
        - 对 252 日累计序列做最近 20 日时间序列 zscore，min_periods=15，
          ddof=0；标准差为 0 时返回 0。
        - 个股对自身对应商品周期篮子收益的 60 日滚动 beta：
          cov(个股收益, 篮子收益) / var(篮子收益)，min_periods=40，
          ddof=1；篮子方差为 0 时返回 0。
        - 最终因子 = -zscore * rolling_beta。

    输出仅包含 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    缺失输入、行业分类缺失、窗口不足等情况保留缺失，不回填未来数据。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_pctchange"],
        "AShareSWIndustriesClass": [
            "s_info_windcode",
            "sw_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareIndustriesCode": [
            "industriescode",
            "industriesname",
            "levelnum",
            "used",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"输入表 {table} 缺少字段：{missing}")

    def _clean_str(s):
        s2 = s.astype("string").str.strip()
        return s2.mask(s2.eq(""), pd.NA)

    def _to_dt(s):
        if pd.api.types.is_datetime64_any_dtype(s):
            return pd.to_datetime(s, errors="coerce").dt.normalize()
        s2 = s.astype("string").str.strip()
        s2 = s2.mask(s2.eq(""), pd.NA)
        return pd.to_datetime(s2, errors="coerce").dt.normalize()

    def _empty_result():
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历：严格使用 AShareCalendar.trade_days，并只保留 2020-01-01 起的交易日
    calendar_raw = df["AShareCalendar"].copy()
    calendar_raw["trade_days"] = _to_dt(calendar_raw["trade_days"])
    calendar = (
        pd.Series(calendar_raw["trade_days"].dropna().unique())
        .sort_values()
        .reset_index(drop=True)
    )
    calendar = calendar[calendar >= pd.Timestamp("2020-01-01")].reset_index(drop=True)
    if calendar.empty:
        return _empty_result()

    # 日行情：S_DQ_PCTCHANGE 为百分比日涨跌幅，直接使用原值
    prices = df["AShareEODPrices"].copy()
    prices = prices.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_dq_pctchange": "ret",
        }
    )
    prices["instrument"] = _clean_str(prices["instrument"])
    prices["date"] = _to_dt(prices["date"])
    prices["ret"] = pd.to_numeric(prices["ret"], errors="coerce")

    prices = prices.dropna(subset=["instrument", "date", "ret"])
    prices = prices[prices["date"] >= pd.Timestamp("2020-01-01")]
    prices = prices[prices["date"].isin(calendar)]
    if prices.empty:
        return _empty_result()

    # 同证券同交易日去重：不依赖查询返回顺序
    prices = (
        prices.groupby(["date", "instrument"], as_index=False)["ret"]
        .mean()
        .sort_values(["date", "instrument"], kind="mergesort")
        .reset_index(drop=True)
    )

    # 申万行业代码表：识别上游资源行业 SW 一级行业代码
    ind_codes = df["AShareIndustriesCode"].copy()
    ind_codes["industriescode"] = _clean_str(ind_codes["industriescode"])
    ind_codes["industriesname"] = _clean_str(ind_codes["industriesname"])
    ind_codes["levelnum_num"] = pd.to_numeric(ind_codes["levelnum"], errors="coerce")

    upstream_names = ["石油石化", "煤炭", "有色金属", "钢铁", "基础化工", "建筑材料"]
    upstream_mask = (
        ind_codes["industriesname"].isin(upstream_names)
        & ind_codes["levelnum_num"].eq(1)
    )
    upstream_codes = set(
        ind_codes.loc[upstream_mask, "industriescode"].dropna().astype(str)
    )

    # 个股申万行业分类：按 entry_dt / remove_dt 做当时有效版本对齐
    ind = df["AShareSWIndustriesClass"].copy()
    ind = ind.rename(columns={"s_info_windcode": "instrument"})
    ind["instrument"] = _clean_str(ind["instrument"])
    ind["sw_ind_code"] = _clean_str(ind["sw_ind_code"])
    ind["entry_dt"] = _to_dt(ind["entry_dt"])
    ind["remove_dt"] = _to_dt(ind["remove_dt"])

    ind = ind.dropna(subset=["instrument", "entry_dt", "sw_ind_code"])
    if ind.empty:
        return _empty_result()

    ind_use = ind[["instrument", "sw_ind_code", "entry_dt", "remove_dt"]].copy()
    ind_use = ind_use[ind_use["instrument"].isin(prices["instrument"].unique())]
    if ind_use.empty:
        return _empty_result()

    # 不使用 merge_asof：先按证券展开行业分类记录，再筛选 entry_dt <= date 且
    # remove_dt 未失效的记录，最后按日期、证券保留 entry_dt 最新的一条。
    aligned = prices[["date", "instrument"]].merge(
        ind_use, on="instrument", how="left", sort=False
    )
    active_mask = aligned["entry_dt"].le(aligned["date"]) & (
        aligned["remove_dt"].isna() | aligned["date"].le(aligned["remove_dt"])
    )
    aligned_active = aligned.loc[active_mask].copy()
    if aligned_active.empty:
        return _empty_result()

    aligned_active = (
        aligned_active.sort_values(
            ["date", "instrument", "entry_dt"], kind="mergesort"
        )
        .drop_duplicates(["date", "instrument"], keep="last")
    )
    industry_panel = aligned_active[["date", "instrument", "sw_ind_code"]]

    # 左连接行业面板，不因行业分类缺失而误删其他股票日行情
    merged = prices.merge(
        industry_panel, on=["date", "instrument"], how="left", sort=False
    )
    if merged.empty:
        return _empty_result()

    # 当前股票在当日是否属于上游资源行业篮子，且当日收益可计算
    merged["is_upstream"] = (
        merged["sw_ind_code"].isin(upstream_codes).fillna(False).astype(bool)
    )
    merged["own_up_valid"] = merged["is_upstream"] & merged["ret"].notna()

    # 每个交易日上游资源行业股票等权平均基础
    upstream_valid = merged["is_upstream"] & merged["ret"].notna()
    total = (
        merged.loc[upstream_valid]
        .groupby("date", as_index=False)
        .agg(total_sum=("ret", "sum"), total_count=("ret", "count"))
    )
    if total.empty:
        total_sum = pd.Series(0.0, index=calendar)
        total_count = pd.Series(0, index=calendar)
    else:
        total_sum = (
            total.set_index("date")["total_sum"].reindex(calendar).fillna(0.0)
        )
        total_count = (
            total.set_index("date")["total_count"]
            .reindex(calendar)
            .fillna(0)
            .astype(int)
        )

    # 日频宽表：行是交易日，列是证券
    ret_wide = merged.pivot_table(
        index="date",
        columns="instrument",
        values="ret",
        aggfunc="first",
        dropna=False,
    )
    ret_wide = ret_wide.reindex(index=calendar)

    own_up_wide = merged.pivot_table(
        index="date",
        columns="instrument",
        values="own_up_valid",
        aggfunc="first",
        dropna=False,
    )
    own_up_wide = (
        own_up_wide.reindex(index=calendar, columns=ret_wide.columns)
        .fillna(False)
        .astype(bool)
    )

    # 构造每只股票对应的 BASKET_RETURN：
    # 对上游资源行业股票等权平均并剔除当前股票自身；
    # 剔除后可用股票数少于 5 只则返回缺失。
    own_ret_for_sub = ret_wide.where(own_up_wide, 0.0)
    basket_sum = own_ret_for_sub.rsub(total_sum, axis=0)
    basket_count = own_up_wide.astype(int).rsub(total_count, axis=0)
    basket_count_valid = basket_count.where(basket_count >= 5)
    basket = basket_sum.div(basket_count_valid)

    # SUM(BASKET_RETURN, 252)，min_periods=200
    basket_252 = basket.rolling(window=252, min_periods=200).sum()

    # ZSCORE(SUM(...), 20)，min_periods=15，ddof=0；标准差为 0 时返回 0
    roll_mean = basket_252.rolling(window=20, min_periods=15).mean()
    roll_std = basket_252.rolling(window=20, min_periods=15).std(ddof=0)
    zscore = (basket_252 - roll_mean) / roll_std
    zero_std = roll_std.eq(0) & basket_252.notna() & roll_mean.notna()
    zscore = zscore.mask(zero_std, 0.0)

    # ROLLING_BETA(个股收益, BASKET_RETURN, 60, 40)
    # 使用成对有效观测计算滚动协方差和篮子方差，ddof=1
    pair_mask = ret_wide.notna() & basket.notna()
    x = ret_wide.where(pair_mask)
    y = basket.where(pair_mask)

    # 只有有效观测对参与计数，并要求至少 40 个有效观测对
    pair_indicator = pair_mask.astype(float).where(pair_mask)
    n = pair_indicator.rolling(window=60, min_periods=40).sum()

    sum_x = x.rolling(window=60, min_periods=40).sum()
    sum_y = y.rolling(window=60, min_periods=40).sum()
    sum_xy = (x * y).rolling(window=60, min_periods=40).sum()
    sum_y2 = (y * y).rolling(window=60, min_periods=40).sum()

    cov_num = sum_xy - (sum_x * sum_y / n)
    var_num = sum_y2 - (sum_y * sum_y / n)

    cov = cov_num / (n - 1.0)
    basket_var = var_num / (n - 1.0)

    beta = cov / basket_var
    beta = beta.mask(basket_var.eq(0) & n.notna(), 0.0)

    # 最终因子：-ZSCORE(...) * ROLLING_BETA(...)
    factor_wide = -zscore * beta
    factor_wide = factor_wide.replace([float("inf"), float("-inf")], float("nan"))

    # 输出证券范围：当日具备有效日收益和有效行业分类数据的 A 股股票
    eligible = merged.loc[
        merged["sw_ind_code"].notna(), ["date", "instrument"]
    ].drop_duplicates()
    if eligible.empty:
        return _empty_result()

    date_pos = factor_wide.index.get_indexer(eligible["date"])
    inst_pos = factor_wide.columns.get_indexer(eligible["instrument"])
    valid_pos = (date_pos >= 0) & (inst_pos >= 0)

    eligible = eligible.loc[valid_pos].copy()
    date_pos = date_pos[valid_pos]
    inst_pos = inst_pos[valid_pos]

    if eligible.empty:
        return _empty_result()

    factor_values = factor_wide.to_numpy()
    eligible["factor"] = factor_values[date_pos, inst_pos]

    result = (
        eligible[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"], kind="mergesort")
        .reset_index(drop=True)
    )
    result["factor"] = (
        pd.to_numeric(result["factor"], errors="coerce")
        .replace([float("inf"), float("-inf")], float("nan"))
    )
    return result
