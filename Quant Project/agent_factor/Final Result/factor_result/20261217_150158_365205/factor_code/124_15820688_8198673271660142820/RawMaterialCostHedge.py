# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：wind_catalog无木浆或废纸日度现货价、原料成本占营业成本比例和自制浆比例字段；本因子以原材料生产行业股票等权日收益作为原料价格冲击的市场隐含代理，以个股收益对该冲击的滚动beta作为净成本敏感度。该代理含股票市场风险溢价和需求冲击，不是现货价格本身。
# 假设/待确认：仅取beta<0部分作为成本敞口：原料行业收益上涨时，负beta股票收益倾向下跌，符合原料成本上升压缩毛利的机制；beta>=0可能是上游受益者或成本转嫁者，不计入负向敞口。
# 假设/待确认：自制浆比例提高应表现为负beta绝对值下降；原料成本占比越高应表现为负beta绝对值上升。beta同时受产品价格、库存成本、套保、需求和其他风险影响，存在测量误差。
# 假设/待确认：原材料行业标记由Wind行业分类生成，仅用于构造共同基准，不用于筛选目标股票；目标股票仍为所有具备公式所需有效数据的股票。
# 假设/待确认：等权行业收益剔除缺失和停牌；滚动beta使用截至观察日可得日收益，不使用未来数据；窗口不足或有效配对少于60个保留缺失。
# 假设/待确认：未使用原报告公司、项目进度或固定代码作为常量或股票池。

import pandas as pd


def _parse_wind_date(series):
    """解析 Wind 日期字段，兼容 datetime、YYYYMMDD 字符串或数值。"""
    if pd.api.types.is_datetime64_any_dtype(series):
        return pd.to_datetime(series, errors="coerce")

    text = (
        series.astype("string")
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    parsed = pd.to_datetime(text, format="%Y%m%d", errors="coerce")

    need_retry = parsed.isna() & text.notna()
    if need_retry.any():
        retry = pd.to_datetime(text[need_retry], format="mixed", errors="coerce")
        parsed = parsed.copy()
        parsed.loc[need_retry] = retry
    return parsed


def _clean_wind_code(series):
    """清理 Wind 代码字段，兼容数值转字符串、尾部 .0 和空值。"""
    text = (
        series.astype("string")
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )
    text = text.where(
        text.notna()
        & text.ne("")
        & text.ne("None")
        & text.ne("nan")
    )
    return text


def compute_RawMaterialCostHedge(df):
    """
    计算 RawMaterialCostHedge 因子。

    公式：
        RANK(-CUMRET(GROUP_MEAN(S_DQ_PCTCHANGE, RAW_MATERIALS_INDUSTRY_FLAG), 20)
             * MAX(0, -ROLLING_BETA(S_DQ_PCTCHANGE,
                                    GROUP_MEAN(S_DQ_PCTCHANGE, RAW_MATERIALS_INDUSTRY_FLAG),
                                    120)))

    口径：
        1. AShareIndustriesClass 按 entry_dt/remove_dt 做 point-in-time 有效区间判断，
           不猜测 cur_sign 的枚举含义。Wind 行业分类一级行业代码为两位，
           一级行业代码 15 表示材料（原材料生产行业）；仅使用一级行业代码映射，
           不用子行业编码前缀或业务名称猜测。
        2. 该原材料行业标记只用于构造 GROUP_MEAN 的共同基准 B_t，
           不用于筛选目标股票；分类缺失的股票不参与 B_t，但仍保留在目标股票池中。
        3. B_t 为每个交易日全部原材料行业且日收益有效股票的等权平均日收益。
        4. CUMRET 对 B_t 按 20 个 A 股交易日滚动复合，min_periods=20。
        5. 每只股票在 120 个 A 股交易日窗口内对 B_t 做含截距 OLS，
           取斜率 beta，有效配对 min_periods=60。
        6. MAX(0, -beta) 只保留负向原料成本敞口；最后按日横截面升序百分位排名。
    """
    required_columns = {
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_pctchange"],
        "AShareIndustriesClass": [
            "s_info_windcode",
            "wind_ind_code",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是字典，键为表名，值为对应的 DataFrame。")

    for table, columns in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        missing = [col for col in columns if col not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少必要字段：{missing}")

    # 独立工作表，保持传入数据不变
    eod = df["AShareEODPrices"].copy()
    ind = df["AShareIndustriesClass"].copy()
    calendar = df["AShareCalendar"].copy()

    # 建立 2020-01-01 起的 A 股交易日序列
    calendar_dates = (
        _parse_wind_date(calendar["trade_days"])
        .dt.normalize()
        .dropna()
        .drop_duplicates()
        .sort_values()
    )
    start_date = pd.Timestamp("2020-01-01")
    trade_days = calendar_dates[calendar_dates >= start_date].reset_index(drop=True)

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    if trade_days.empty:
        return empty_result

    # 日行情整理
    eod["date"] = _parse_wind_date(eod["trade_dt"]).dt.normalize()
    eod["instrument"] = _clean_wind_code(eod["s_info_windcode"])
    eod["y"] = pd.to_numeric(eod["s_dq_pctchange"], errors="coerce")
    eod["y"] = eod["y"].replace([float("inf"), float("-inf")], float("nan"))

    eod = eod.dropna(subset=["date", "instrument"])
    eod = eod[eod["date"] >= start_date]
    eod = eod[eod["date"].isin(trade_days)]
    eod = (
        eod.sort_values(["date", "instrument"], kind="mergesort")
        .drop_duplicates(["date", "instrument"], keep="last")
        .reset_index(drop=True)
    )

    if eod.empty:
        return empty_result

    # 每只证券在其 2020 年后首个和最后一个有效行情日之间保留完整交易日面板
    bounds = (
        eod.groupby("instrument", as_index=False)
        .agg(min_date=("date", "min"), max_date=("date", "max"))
    )

    trade_day_frame = pd.DataFrame({"date": trade_days})
    trade_day_frame["_key"] = 1
    bounds["_key"] = 1

    panel = trade_day_frame.merge(bounds, on="_key", how="inner")
    panel = panel[
        (panel["date"] >= panel["min_date"])
        & (panel["date"] <= panel["max_date"])
    ]
    panel = panel[["date", "instrument"]].drop_duplicates().reset_index(drop=True)
    panel = panel.merge(
        eod[["date", "instrument", "y"]],
        on=["date", "instrument"],
        how="left",
    )
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 行业分类整理：只用于构造共同基准 B_t，不筛选目标股票
    ind["instrument"] = _clean_wind_code(ind["s_info_windcode"])
    ind["entry_dt"] = _parse_wind_date(ind["entry_dt"]).dt.normalize()
    ind["remove_dt"] = _parse_wind_date(ind["remove_dt"]).dt.normalize()
    ind["wind_code"] = _clean_wind_code(ind["wind_ind_code"])

    ind = ind.dropna(subset=["instrument", "entry_dt"])

    # Wind 行业分类一级行业代码为两位；一级行业代码 15 表示材料（原材料生产行业）。
    # 仅使用一级行业代码映射，不猜测子行业编码或业务含义。
    raw_materials_level1_code = "15"
    ind["level1_code"] = ind["wind_code"].str.slice(0, 2)

    code_present = (
        ind["wind_code"].notna()
        & ind["wind_code"].str.len().fillna(0).gt(0)
    )
    raw_record = (
        ind["level1_code"]
        .eq(raw_materials_level1_code)
        .fillna(False)
        .astype("float64")
    )
    ind["raw_record"] = raw_record.where(code_present)

    # 同一证券同一 entry_dt 若有重复记录，按确定性排序后保留最后一条。
    # 不用 cur_sign 猜测枚举含义，只按 entry_dt/remove_dt 判断时点有效性。
    ind_records = (
        ind.sort_values(
            ["entry_dt", "instrument", "remove_dt", "wind_code"],
            na_position="last",
        )
        .drop_duplicates(["entry_dt", "instrument"], keep="last")
        .sort_values(["entry_dt", "instrument"])
        .reset_index(drop=True)
    )

    # point-in-time 匹配：观察日只使用 entry_dt <= date 的最近一条行业记录
    if ind_records.empty:
        panel["entry_dt"] = pd.NaT
        panel["remove_dt"] = pd.NaT
        panel["raw_record"] = float("nan")
    else:
        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            ind_records[
                ["instrument", "entry_dt", "remove_dt", "raw_record"]
            ].sort_values(["entry_dt", "instrument"]),
            left_on="date",
            right_on="entry_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )

    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 有效分类记录：entry_dt <= date 且 (remove_dt 为空或 date < remove_dt)。
    date_ok = panel["entry_dt"].notna()
    remove_ok = panel["remove_dt"].isna() | (panel["date"] < panel["remove_dt"])
    valid_ind = date_ok & remove_ok

    # 原材料行业为 1，非原材料为 0；无有效分类为 NaN。
    panel["raw_flag"] = panel["raw_record"].where(valid_ind)

    # GROUP_MEAN：每个交易日对原材料行业且日收益有效的股票等权平均
    b_series = (
        panel.loc[
            panel["raw_flag"].eq(1) & panel["y"].notna(),
            ["date", "y"],
        ]
        .groupby("date", sort=True)["y"]
        .mean()
    )
    b_series = b_series.reindex(pd.DatetimeIndex(trade_days))

    # CUMRET：对 B_t 按 20 个 A 股交易日滚动复合，min_periods=20
    b_cum20 = (
        (1.0 + b_series)
        .rolling(window=20, min_periods=20)
        .apply(lambda x: x.prod() - 1.0, raw=True)
    )

    panel["B"] = panel["date"].map(b_series)
    panel["B_cum20"] = panel["date"].map(b_cum20)

    # ROLLING_BETA：按证券、按交易日排序，120 日窗口，至少 60 个有效配对观测
    tmp = panel[["instrument", "date", "y", "B"]].copy()
    tmp["_row_id"] = tmp.index
    tmp = tmp.sort_values(["instrument", "date"]).reset_index(drop=True)

    valid_pair = tmp["y"].notna() & tmp["B"].notna()
    valid_pair = valid_pair & tmp["y"].ne(float("inf")) & tmp["y"].ne(float("-inf"))
    valid_pair = valid_pair & tmp["B"].ne(float("inf")) & tmp["B"].ne(float("-inf"))

    tmp["_n"] = valid_pair.astype("float64")
    tmp["_x"] = tmp["B"].where(valid_pair, 0.0)
    tmp["_z"] = tmp["y"].where(valid_pair, 0.0)
    tmp["_xx"] = tmp["_x"] * tmp["_x"]
    tmp["_xz"] = tmp["_x"] * tmp["_z"]

    roll_cols = ["_n", "_x", "_z", "_xx", "_xz"]
    rolling_sums = (
        tmp.groupby("instrument", sort=False)[roll_cols]
        .rolling(window=120, min_periods=1)
        .sum()
    )
    rolling_sums = rolling_sums.reset_index(level=0, drop=True)
    rolling_sums.columns = ["n_sum", "x_sum", "z_sum", "xx_sum", "xz_sum"]
    tmp = tmp.join(rolling_sums)

    denominator = tmp["n_sum"] * tmp["xx_sum"] - tmp["x_sum"] * tmp["x_sum"]
    numerator = tmp["n_sum"] * tmp["xz_sum"] - tmp["x_sum"] * tmp["z_sum"]
    beta = numerator / denominator
    beta = beta.where(tmp["n_sum"] >= 60)
    beta = beta.where(denominator.ne(0))
    beta = beta.replace([float("inf"), float("-inf")], float("nan"))
    tmp["beta"] = beta

    beta_by_row = pd.Series(tmp["beta"].values, index=tmp["_row_id"].values)
    panel["beta"] = beta_by_row.reindex(panel.index)

    # MAX(0, -beta)：仅保留负向原料成本敞口
    max_negative_beta = (-panel["beta"]).clip(lower=0)

    # -CUMRET * MAX(0, -beta)
    score = -panel["B_cum20"] * max_negative_beta
    score = score.replace([float("inf"), float("-inf")], float("nan"))

    # RANK：每个观察日横截面百分位排名，升序，并列取平均
    panel["factor"] = panel.groupby("date", sort=False)["score"].rank(
        method="average",
        pct=True,
        ascending=True,
    )
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
