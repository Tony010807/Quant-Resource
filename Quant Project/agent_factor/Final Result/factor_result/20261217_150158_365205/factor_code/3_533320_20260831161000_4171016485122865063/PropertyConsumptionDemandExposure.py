# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未给出可量化的收入敞口拆分，所得Wind表索引中也无日频商品房成交或装修高频数据；研究约定用地产链与可选消费行业股票等权组合相对全市场组合的20日超额收益作为需求景气冲击的市场化代理。
# 假设/待确认：用个股日收益率对需求组合的滚动回归斜率作为基本面收入敞口的代理，属于价格隐含敞口，会同时包含市场贝塔、流动性与情绪成分，可能放大或稀释真实收入敞口。
# 假设/待确认：需求链申万一级行业集合、20日与120日窗口、60日最少观测均为研究约定，原文未作规定。
# 假设/待确认：若需求改善被渠道库存或价格竞争吸收而未能转化为订单，机制传导会减弱。
# 假设/待确认：未设置行业白名单，所有具备足够日行情与行业归属的股票按同一公式计算；行业仅用作基准组合构造。
# 假设/待确认：停牌日与缺失日直接剔除，不做插值与衰减处理；回归样本不足保留缺失。

import pandas as pd


def compute_PropertyConsumptionDemandExposure(df):
    """
    计算 PropertyConsumptionDemandExposure 因子（地产与消费需求敞口）。

    已审核口径（Wind 映射，日频，不设截面排名、不做行业/市值调整）：
    因子 = demand_shock * demand_beta

    1) demand_shock（需求景气冲击，市场共同值，逐日重算）
       - 对观察日 t，取申万一级行业属于地产链与可选消费集合
         （房地产、建筑材料、建筑装饰、家用电器、轻工制造、商贸零售）
         且当日与 t-20 日均有有效复权收盘价的股票，逐只计算
         20 个交易日累计收益率 adjclose[t]/adjclose[t-20]-1，取等权均值 D_t；
         窗口 t-20..t 内有效收盘价少于 15 日的样本不参与；
         有效需求成分股样本少于 10 只则当日 D_t 缺失。
       - 再取当日全部满足同样窗口的 A 股股票等权 20 日累计收益率均值 M_t。
       - 输出 D_t - M_t，不做滞后平滑。

    2) demand_beta（需求敞口，逐日滚动回归斜率）
       - 对每只有申万一级行业归属的股票，用过去 120 个交易日
         （min_periods=60）的日简单收益率，对同期地产链与可选消费等权组合
         日收益率做无截距 OLS 回归，取斜率。
       - 组合回归时剔除该股自身：需求成分股 p=(S_r-r)/(n-1)，
         非需求成分股 p=S_r/n，其中 S_r、n 为当日需求链成分股
         （有有效收益）的收益和与个数。
       - 逐日剔除任一方缺失的交易日；可用交易日少于 60 或
         组合日收益率样本方差为 0 时缺失。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为原始记录 DataFrame。必须包含
        AShareEODPrices、AShareSWIndustriesClass、AShareCalendar。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，仅输出 2020-01-01 起的
        A 股交易日，每个交易日和证券最多一行；输入、历史窗口或基期不足处
        factor 为 NaN，不回填。
    """
    # ------------------------------------------------------------------
    # 0. 必填字段声明与校验
    # ------------------------------------------------------------------
    required_columns = {
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
            "s_dq_adjpreclose",
        ],
        "AShareSWIndustriesClass": [
            "s_info_windcode",
            "sw_ind_code",
            "entry_dt",
            "remove_dt",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是以表名为键的字典。")

    for tbl, cols in required_columns.items():
        if tbl not in df or df[tbl] is None:
            raise KeyError(f"缺少原始表: {tbl}")
        miss = [c for c in cols if c not in df[tbl].columns]
        if miss:
            raise KeyError(f"原始表 {tbl} 缺少字段: {miss}")

    # 申万一级行业代码（申万2021版）集合：
    # 房地产、建筑材料、建筑装饰、家用电器、轻工制造、商贸零售
    DEMAND_SW_CODES = {"801180", "801710", "801720", "801110", "801140", "801200"}

    def _norm_sw(x):
        """规范化申万行业代码：去除空白与 .SI 等后缀。"""
        if pd.isna(x):
            return None
        s = str(x).strip()
        if s == "" or s.lower() == "nan":
            return None
        if "." in s:
            s = s.split(".")[0]
        return s

    def _is_demand_code(s):
        """判断规范化后的申万一级行业代码是否属于地产链与可选消费集合。"""
        if s is None:
            return False
        if pd.isna(s):
            return False
        ss = str(s).strip()
        if ss == "" or ss.lower() == "nan":
            return False
        if ss in DEMAND_SW_CODES:
            return True
        if len(ss) >= 6 and ss[:6] in DEMAND_SW_CODES:
            return True
        return False

    start_date = pd.Timestamp("2020-01-01")

    # ------------------------------------------------------------------
    # 1. 交易日历（严格使用传入的交易日）
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    trade_days = (
        cal["trade_days"].dropna().drop_duplicates().sort_values().reset_index(drop=True)
    )

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 2. 个股复权收盘价（日行情）
    #    2020-01-01 之前记录不读取，避免用 2019 年及更早数据做窗口热身。
    # ------------------------------------------------------------------
    prices = df["AShareEODPrices"][
        ["s_info_windcode", "trade_dt", "s_dq_adjclose"]
    ].copy()
    prices["trade_dt"] = pd.to_datetime(prices["trade_dt"], errors="coerce")
    prices["s_dq_adjclose"] = pd.to_numeric(prices["s_dq_adjclose"], errors="coerce")
    prices = prices.dropna(subset=["s_info_windcode", "trade_dt"])
    prices = prices.loc[prices["trade_dt"] >= start_date].copy()
    prices = (
        prices.sort_values(["trade_dt", "s_info_windcode"])
        .drop_duplicates(["s_info_windcode", "trade_dt"], keep="last")
        .rename(
            columns={
                "s_info_windcode": "instrument",
                "trade_dt": "date",
                "s_dq_adjclose": "adjclose",
            }
        )
    )

    if prices.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 观察网格：2020-01-01 起至价格数据最大日之间的全部 A 股交易日。
    # 2020 年初窗口不足的观察日自然保留缺失。
    pmax = prices["date"].max()
    grid_dates = trade_days[
        (trade_days >= start_date) & (trade_days <= pmax)
    ].reset_index(drop=True)
    if grid_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    instruments = pd.Index(prices["instrument"].unique(), name="instrument")
    panel = pd.MultiIndex.from_product(
        [grid_dates, instruments], names=["date", "instrument"]
    ).to_frame(index=False)
    panel = panel.merge(prices, on=["date", "instrument"], how="left")

    # ------------------------------------------------------------------
    # 3. 申万一级行业归属（按 entry_dt/remove_dt 区间截取观察日生效行业）
    # ------------------------------------------------------------------
    inds = df["AShareSWIndustriesClass"][
        ["s_info_windcode", "sw_ind_code", "entry_dt", "remove_dt"]
    ].copy()
    inds["entry_dt"] = pd.to_datetime(inds["entry_dt"], errors="coerce")
    inds["remove_dt"] = pd.to_datetime(inds["remove_dt"], errors="coerce")
    inds = inds.dropna(subset=["s_info_windcode", "entry_dt"])
    inds = inds.rename(columns={"s_info_windcode": "instrument"})
    inds["sw_code_norm"] = inds["sw_ind_code"].map(_norm_sw)
    inds = inds.dropna(subset=["sw_code_norm"])
    inds = (
        inds.sort_values(["entry_dt", "instrument"])
        .drop_duplicates(["entry_dt", "instrument"], keep="last")
    )

    panel_sorted = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    if inds.empty:
        panel_sorted["sw_code_norm"] = None
    else:
        inds_sorted = inds[
            ["entry_dt", "remove_dt", "sw_code_norm", "instrument"]
        ].sort_values(["entry_dt", "instrument"])
        panel_sorted = pd.merge_asof(
            panel_sorted,
            inds_sorted,
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
        )
        # 仅当行业记录在观察日仍然有效时保留
        valid_assign = panel_sorted["remove_dt"].isna() | (
            panel_sorted["remove_dt"] > panel_sorted["date"]
        )
        panel_sorted.loc[~valid_assign, "sw_code_norm"] = None

    panel = panel_sorted

    # 需求链行业标记（离散信号，可连续多日同值）
    panel["is_demand"] = (
        panel["sw_code_norm"].map(_is_demand_code).fillna(False).astype(bool)
    )

    # ------------------------------------------------------------------
    # 4. 时间序列排序 + 日简单收益率
    # ------------------------------------------------------------------
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["adjclose"] = pd.to_numeric(panel["adjclose"], errors="coerce")
    panel["prev_close"] = panel.groupby("instrument", sort=False)["adjclose"].shift(1)
    panel["ret"] = panel["adjclose"] / panel["prev_close"] - 1.0
    panel["ret"] = panel["ret"].replace(
        [float("inf"), -float("inf")], float("nan")
    )
    panel["ret"] = pd.to_numeric(panel["ret"], errors="coerce")

    # ------------------------------------------------------------------
    # 5. 需求链等权组合日收益（同日截面 S_r、n）
    # ------------------------------------------------------------------
    dem_ret = panel.loc[
        panel["is_demand"] & panel["ret"].notna(), ["date", "ret"]
    ].copy()
    if not dem_ret.empty:
        dem_daily = (
            dem_ret.groupby("date")["ret"]
            .agg(["sum", "count"])
            .rename(columns={"sum": "S_t", "count": "n_t"})
        )
        panel = panel.merge(dem_daily, left_on="date", right_index=True, how="left")
    else:
        panel["S_t"] = float("nan")
        panel["n_t"] = float("nan")

    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # ------------------------------------------------------------------
    # 6. 无截距 OLS 斜率（demand_beta）
    #    需求成分股：p=(S_t-r)/(n-1)；非需求成分股：p=S_t/n
    #    slope = sum(r*p) / sum(p^2)
    # ------------------------------------------------------------------
    panel["p"] = pd.Series(index=panel.index, dtype="float64")

    ret_ok = panel["ret"].notna()
    dem_mask = (
        panel["is_demand"]
        & ret_ok
        & panel["S_t"].notna()
        & (panel["n_t"] >= 2)
    )
    non_mask = (
        (~panel["is_demand"])
        & ret_ok
        & panel["S_t"].notna()
        & (panel["n_t"] >= 1)
    )

    panel.loc[dem_mask, "p"] = (
        panel.loc[dem_mask, "S_t"] - panel.loc[dem_mask, "ret"]
    ) / (panel.loc[dem_mask, "n_t"] - 1.0)
    panel.loc[non_mask, "p"] = panel.loc[non_mask, "S_t"] / panel.loc[non_mask, "n_t"]

    panel["p"] = panel["p"].replace(
        [float("inf"), -float("inf")], float("nan")
    )
    panel["p"] = pd.to_numeric(panel["p"], errors="coerce")

    panel["num_term"] = panel["ret"] * panel["p"]
    panel["den_term"] = panel["p"] * panel["p"]

    num_sum = (
        panel.groupby("instrument", sort=False)["num_term"]
        .rolling(120, min_periods=60)
        .sum()
    )
    num_sum = num_sum.reset_index(level=0, drop=True).reindex(panel.index)

    den_sum = (
        panel.groupby("instrument", sort=False)["den_term"]
        .rolling(120, min_periods=60)
        .sum()
    )
    den_sum = den_sum.reset_index(level=0, drop=True).reindex(panel.index)

    panel["num_sum"] = num_sum
    panel["den_sum"] = den_sum

    beta = panel["num_sum"] / panel["den_sum"]
    beta = beta.replace([float("inf"), -float("inf")], float("nan"))
    beta = pd.to_numeric(beta, errors="coerce")
    beta = beta.mask(panel["den_sum"] <= 0)

    # 组合日收益率样本方差为 0 时输出缺失
    p_sum = (
        panel.groupby("instrument", sort=False)["p"]
        .rolling(120, min_periods=60)
        .sum()
    )
    p_sum = p_sum.reset_index(level=0, drop=True).reindex(panel.index)

    p_cnt = (
        panel.groupby("instrument", sort=False)["p"]
        .rolling(120, min_periods=60)
        .count()
    )
    p_cnt = p_cnt.reset_index(level=0, drop=True).reindex(panel.index)

    var_num = panel["den_sum"] - (p_sum * p_sum) / p_cnt
    beta = beta.mask((p_cnt < 60) | (var_num <= 0))
    panel["beta"] = beta

    # ------------------------------------------------------------------
    # 7. 需求景气冲击（demand_shock）：D_t - M_t
    # ------------------------------------------------------------------
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    panel["adjclose_lag20"] = panel.groupby("instrument", sort=False)[
        "adjclose"
    ].shift(20)

    valid_cnt = (
        panel.groupby("instrument", sort=False)["adjclose"]
        .rolling(21, min_periods=1)
        .count()
    )
    valid_cnt = valid_cnt.reset_index(level=0, drop=True).reindex(panel.index)
    panel["valid_cnt"] = valid_cnt

    panel["cum20"] = panel["adjclose"] / panel["adjclose_lag20"] - 1.0
    panel["cum20"] = panel["cum20"].replace(
        [float("inf"), -float("inf")], float("nan")
    )
    panel["cum20"] = pd.to_numeric(panel["cum20"], errors="coerce")
    panel.loc[panel["valid_cnt"] < 15, "cum20"] = float("nan")
    panel.loc[
        panel["adjclose"].isna() | panel["adjclose_lag20"].isna(), "cum20"
    ] = float("nan")

    # D_t：需求链成分股等权 20 日累计收益（有效样本 >=10 才有效）
    dem_cum = panel.loc[
        panel["is_demand"] & panel["cum20"].notna(), ["date", "cum20"]
    ].copy()
    if not dem_cum.empty:
        D = (
            dem_cum.groupby("date")["cum20"]
            .agg(["mean", "count"])
            .rename(columns={"mean": "D_t", "count": "D_cnt"})
        )
        D.loc[D["D_cnt"] < 10, "D_t"] = float("nan")
        D_t = D["D_t"]
    else:
        D_t = pd.Series(dtype="float64", name="D_t")

    # M_t：当日全部满足同样窗口的 A 股股票等权 20 日累计收益
    all_cum = panel.loc[panel["cum20"].notna(), ["date", "cum20"]].copy()
    if not all_cum.empty:
        M_t = all_cum.groupby("date")["cum20"].mean().rename("M_t")
    else:
        M_t = pd.Series(dtype="float64", name="M_t")

    if D_t.empty and M_t.empty:
        panel["demand_shock"] = float("nan")
    else:
        shock = pd.concat([D_t, M_t], axis=1)
        shock["demand_shock"] = shock["D_t"] - shock["M_t"]
        shock_df = shock["demand_shock"].reset_index()
        shock_df.columns = ["date", "demand_shock"]
        panel = panel.merge(shock_df, on="date", how="left")

    # ------------------------------------------------------------------
    # 8. 因子 = demand_shock * demand_beta
    # ------------------------------------------------------------------
    panel["factor"] = panel["demand_shock"] * panel["beta"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), -float("inf")], float("nan")
    )
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")

    # ------------------------------------------------------------------
    # 9. 输出：仅 2020-01-01 起、有申万一级行业归属的 A 股交易日
    # ------------------------------------------------------------------
    out = panel.loc[
        (panel["date"] >= start_date) & panel["sw_code_norm"].notna(),
        ["date", "instrument", "factor"],
    ].copy()
    out = out.drop_duplicates(subset=["date", "instrument"])
    out = out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return out
