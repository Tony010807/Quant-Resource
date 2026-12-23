# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文使用精选券商方法，但Wind索引没有稳定可得的券商质量或历史评级准确性字段；这里使用全部覆盖机构的积极评级占比作为代理，未保留精选券商约束。
# 假设/待确认：统一评级映射为买入、增持、跑赢行业等记1，中性、持有、减持、卖出等记0；映射规则全样本一致。
# 假设/待确认：同一机构同日多条评级按最新一条处理；至少5条评级记录才计入，避免覆盖过少噪声。
# 假设/待确认：无评级覆盖的股票保留缺失，不填充；不设行业限制。
# 假设/待确认：评级发布为事件驱动数据，可能连续多日同值；每日新增评级记录会改变窗口内占比。

import pandas as pd


def compute_PositiveRatingRatio(df):
    """
    计算 PositiveRatingRatio 因子。

    因子定义：
    对每只股票，在观察日及之前 20 个交易日内，统计有效评级记录中
    RATING_SCORE=1（积极评级）的记录数占比。
    同一机构同日重复评级只保留最新一条；有效评级记录数小于 5 或分母为 0 时返回缺失。
    仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。

    参数
    ----------
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。
        必须包含 AShareStockRating 和 AShareCalendar 两张表。

    返回
    ----------
    pandas.DataFrame
        包含 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareStockRating": [
            "s_info_windcode",
            "s_est_estnewtime_inst",
            "s_est_institute",
            "s_est_rating_inst",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表和列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    # 使用独立工作表，保持传入数据不变
    ratings_raw = df["AShareStockRating"].copy()
    calendar = df["AShareCalendar"].copy()

    # 建立交易日历，仅保留 2020-01-01 起的 A 股交易日
    calendar["trade_days"] = pd.to_datetime(
        calendar["trade_days"], errors="coerce"
    ).dt.normalize()
    trade_days = (
        calendar["trade_days"]
        .dropna()
        .drop_duplicates()
        .sort_values()
    )
    trade_days = trade_days[
        trade_days >= pd.Timestamp("2020-01-01")
    ].reset_index(drop=True)

    if trade_days.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 证券范围：使用原始评级表中出现的全部股票，保留无评级覆盖股票的缺失语义
    raw_instrument = ratings_raw["s_info_windcode"].astype("string").str.strip()
    instruments = raw_instrument.dropna()
    instruments = (
        instruments[instruments != ""]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )

    if instruments.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 处理评级数据
    ratings = ratings_raw.copy()
    ratings["instrument"] = (
        ratings["s_info_windcode"].astype("string").str.strip()
    )
    ratings["rating_date"] = pd.to_datetime(
        ratings["s_est_estnewtime_inst"], errors="coerce"
    ).dt.normalize()
    ratings["opdate_dt"] = pd.to_datetime(ratings["opdate"], errors="coerce")
    ratings["institute"] = (
        ratings["s_est_institute"].astype("string").str.strip()
    )

    ratings = ratings[
        ratings["instrument"].notna() & (ratings["instrument"] != "")
    ]
    ratings = ratings[ratings["rating_date"].notna()]
    ratings = ratings[ratings["rating_date"] >= pd.Timestamp("2020-01-01")]

    max_trade_day = trade_days.iloc[-1]
    ratings = ratings[ratings["rating_date"] <= max_trade_day]

    # 仅将确实缺失或无效的评级文本视为无效，不用未列举词剔除有效评级
    invalid_tokens = {
        "",
        "nan",
        "none",
        "null",
        "n/a",
        "n.a.",
        "n.a",
        "na",
        "nat",
        "-",
        "--",
        "——",
        "无",
        "缺失",
        "无评级",
        "未评级",
        "暂无",
        "不适用",
    }

    if ratings.empty:
        daily = pd.DataFrame(
            columns=["date", "instrument", "positive", "total"]
        )
    else:
        rating_text = (
            ratings["s_est_rating_inst"].astype("string").str.strip()
        )
        text_lower = rating_text.str.lower()
        invalid_mask = text_lower.isin(invalid_tokens) | text_lower.str.contains(
            "无评级|未评级|暂无|不适用",
            regex=True,
            na=False,
        )
        valid_rating = (
            rating_text.notna()
            & (rating_text != "")
            & (~invalid_mask.fillna(False))
        )
        ratings = ratings[valid_rating].copy()

        if ratings.empty:
            daily = pd.DataFrame(
                columns=["date", "instrument", "positive", "total"]
            )
        else:
            # 统一映射：积极评级记 1；其余有效评级记 0，不再因未列举词丢弃记录
            ratings["rating_text"] = (
                ratings["s_est_rating_inst"].astype("string").str.strip()
            )
            positive_pattern = (
                "买入|增持|跑赢行业|(?<!不)推荐|强烈推荐|优于大市|强于大市|"
                "超配|增配|outperform|buy|add|overweight|accumulate|recommend"
            )
            is_positive = ratings["rating_text"].str.contains(
                positive_pattern,
                case=False,
                regex=True,
                na=False,
            )
            ratings["RATING_SCORE"] = is_positive.astype(float)

            # 同一机构同日重复只保留最新一条。
            # 机构缺失或无法识别的记录不参与去重，保留为独立有效评级记录。
            ident_mask = (
                ratings["institute"].notna()
                & (ratings["institute"] != "")
            )
            inst_lower = ratings["institute"].str.lower()
            inst_invalid = inst_lower.isin(invalid_tokens) | inst_lower.str.contains(
                "未披露|不适用|暂无",
                regex=True,
                na=False,
            )
            ident_mask = ident_mask & (~inst_invalid.fillna(False))

            ident = ratings[ident_mask].copy()
            non_ident = ratings[~ident_mask].copy()

            if not ident.empty:
                ident = ident.sort_values(
                    [
                        "instrument",
                        "rating_date",
                        "institute",
                        "opdate_dt",
                    ],
                    ascending=[True, True, True, True],
                    na_position="first",
                )
                ident = ident.drop_duplicates(
                    subset=["instrument", "rating_date", "institute"],
                    keep="last",
                )

            ratings = pd.concat(
                [ident, non_ident],
                ignore_index=True,
                sort=False,
            )

            # 将评级日期映射到下一个交易日，确保非交易日评级在随后交易日进入窗口
            trade_days_df = pd.DataFrame({"trade_day": trade_days.tolist()})
            trade_days_df = trade_days_df.sort_values("trade_day")
            ratings = ratings.sort_values("rating_date")

            ratings = pd.merge_asof(
                ratings,
                trade_days_df,
                left_on="rating_date",
                right_on="trade_day",
                direction="forward",
            )
            ratings = ratings[ratings["trade_day"].notna()].copy()
            ratings["event_date"] = ratings["trade_day"]

            # 每日每股票统计积极评级数与有效评级总数
            daily = (
                ratings.groupby(
                    ["event_date", "instrument"],
                    as_index=False,
                )
                .agg(
                    positive=("RATING_SCORE", "sum"),
                    total=("RATING_SCORE", "size"),
                )
                .rename(columns={"event_date": "date"})
            )

    # 构建日频面板：交易日 × 证券
    panel = pd.MultiIndex.from_product(
        [trade_days.tolist(), instruments.tolist()],
        names=["date", "instrument"],
    ).to_frame(index=False)

    panel = panel.merge(daily, on=["date", "instrument"], how="left")
    panel["positive"] = panel["positive"].fillna(0)
    panel["total"] = panel["total"].fillna(0)
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)

    # 过去 20 个交易日滚动求和
    panel["positive_roll"] = (
        panel.groupby("instrument")["positive"]
        .rolling(20, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )
    panel["total_roll"] = (
        panel.groupby("instrument")["total"]
        .rolling(20, min_periods=1)
        .sum()
        .reset_index(level=0, drop=True)
    )

    # 计算积极评级占比
    panel["factor"] = panel["positive_roll"] / panel["total_roll"]
    panel["factor"] = panel["factor"].replace(
        [float("inf"), -float("inf")], float("nan")
    )
    panel.loc[panel["total_roll"] < 5, "factor"] = float("nan")
    panel.loc[panel["total_roll"] == 0, "factor"] = float("nan")

    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    return result
