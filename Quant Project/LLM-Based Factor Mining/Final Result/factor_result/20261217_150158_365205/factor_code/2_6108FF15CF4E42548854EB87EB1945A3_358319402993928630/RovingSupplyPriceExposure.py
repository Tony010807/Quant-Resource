# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未提供日频粗纱价格，Wind A股表索引也无商品或粗纱价格表；以粗纱暴露股票同业20日收益作为市场隐含粗纱价格/盈利冲击的日频代理，属于研究约定，不宣称等同实物粗纱价格。
# 假设/待确认：AShareSalesSegment未提供公告日，使用AShareIssuingDatePredict的实际披露日期确定观察日已公告的最新报告期；若实际披露日期缺失，则该报告期不可用，不做回填。
# 假设/待确认：粗纱或玻纤纱相关收入按产品、业务分部名称或描述识别，不使用原文公司名、代码或固定清单；无法明确识别时保留缺失。
# 假设/待确认：同业收益代理可能混入市场、行业和风格因素；通过剔除自身、等权平均和粗纱收入份额交互，仅将个股差异解释为粗纱业务暴露差异。
# 假设/待确认：peer集合要求至少2只其他粗纱暴露股票，否则因子缺失；覆盖数量随财报披露和可得数据变化。
# 假设/待确认：所有低频字段按观察时点实际可得版本对齐，不使用全样本最新修正值回填；缺失、停牌、窗口不足均保留缺失。

import pandas as pd


def compute_RovingSupplyPriceExposure(df):
    """
    计算 RovingSupplyPriceExposure 因子。

    因子逻辑：
    1. 从 Wind 分部收入中按名称识别粗纱、玻纤纱或玻璃纤维纱相关营业收入；
    2. 使用观察日已公告的最新报告期，取该报告期的粗纱相关收入与营业总收入；
    3. 个股粗纱收入占比 = 粗纱相关收入 / 营业总收入，仅在分母 > 0 且分子非缺失时有效；
    4. 对每个观察日，以剔除自身后的、粗纱收入占比 > 0 且 20 日收益有效的股票作为 peer，
       计算 peer 的等权 20 日平均收益；
    5. 因子 = 个股粗纱收入占比 * 剔除自身后的 peer 等权平均 20 日收益；
    6. 有效 peer 少于 2 个、自身窗口不足、财报数据缺失等均保留 NaN。

    返回列：date、instrument、factor。
    仅输出 2020-01-01 起的 A 股交易日，每个交易日和证券最多一行。
    """

    required_columns = {
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "statement_type",
            "actual_ann_dt",
            "ann_dt",
            "tot_oper_rev",
            "oper_rev",
        ],
        "AShareIssuingDatePredict": [
            "s_info_windcode",
            "report_period",
            "s_stm_actual_issuingdate",
        ],
        "AShareEODPrices": [
            "s_info_windcode",
            "trade_dt",
            "s_dq_adjclose",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    # 检查输入表与字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表：{table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少字段：{missing_cols}")

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])

    # 交易日历
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = pd.to_datetime(cal["trade_days"], errors="coerce")
    cal = cal.dropna(subset=["date"]).drop_duplicates(subset=["date"]).sort_values("date")
    all_dates = cal["date"].tolist()
    if not all_dates:
        return empty_result

    # 日行情数据：后复权收盘价
    px = df["AShareEODPrices"][required_columns["AShareEODPrices"]].copy()
    px["instrument"] = px["s_info_windcode"].astype(str)
    px["date"] = pd.to_datetime(px["trade_dt"], errors="coerce")
    px["close"] = pd.to_numeric(px["s_dq_adjclose"], errors="coerce")
    px = px.dropna(subset=["instrument", "date"])
    # 非正价格视为无效，不做填充
    px["close"] = px["close"].where(px["close"] > 0)
    # 同一证券同一交易日若出现重复记录，取最大值作为确定性聚合
    px = px.groupby(["date", "instrument"], as_index=False)["close"].max()
    px = px.sort_values(["date", "instrument"]).reset_index(drop=True)

    max_price_date = px["date"].max()
    start_date = pd.Timestamp("2020-01-01")
    if pd.isna(max_price_date) or max_price_date < start_date:
        return empty_result

    # 输出观察日：2020-01-01 起且不超过行情末日
    output_dates = [d for d in all_dates if d >= start_date and d <= max_price_date]
    if not output_dates:
        return empty_result

    first_output = min(output_dates)
    last_output = max(output_dates)

    # 为计算 20 日收益，需要首个输出日之前 20 个交易日
    all_dates_series = pd.Series(all_dates)
    first_output_idx = int(all_dates_series.searchsorted(first_output, side="left"))
    hist_start_idx = max(0, first_output_idx - 20)
    hist_start = all_dates[hist_start_idx]
    dates_needed = [d for d in all_dates if hist_start <= d <= last_output]

    # 证券范围：由当时可得 A 股行情确定，保留 2020-01-01 后存在行情的证券
    instruments = sorted(px.loc[px["date"] >= start_date, "instrument"].unique().tolist())
    if not instruments:
        return empty_result

    # 构建日期 × 证券的收盘价宽表，并计算 20 日收益
    px_needed = px[
        px["instrument"].isin(instruments) & px["date"].isin(dates_needed)
    ].copy()
    close_wide = px_needed.pivot(index="date", columns="instrument", values="close")
    close_wide = close_wide.reindex(index=dates_needed, columns=instruments)
    close_wide.index.name = "date"

    # 至少 21 个有效收盘价，且 t、t-20 价格有效
    valid_count = close_wide.rolling(window=21, min_periods=21).count()
    lag20 = close_wide.shift(20)
    ret_wide = close_wide.div(lag20) - 1.0
    ret_wide = ret_wide.where(valid_count >= 21)
    ret_wide = ret_wide.replace([float("inf"), float("-inf")], float("nan"))
    ret_wide.index.name = "date"

    # 分部收入：识别粗纱、玻纤纱、玻璃纤维纱相关收入
    seg = df["AShareSalesSegment"][required_columns["AShareSalesSegment"]].copy()
    seg["instrument"] = seg["s_info_windcode"].astype(str)
    seg["report_period"] = pd.to_datetime(seg["report_period"], errors="coerce")
    seg["segment_sales"] = pd.to_numeric(seg["s_segment_sales"], errors="coerce")
    seg["item_text"] = (
        seg["s_segment_item"].astype("string").fillna("")
        + " "
        + seg["s_segment_itemcode"].astype("string").fillna("")
    )
    seg["is_roving"] = seg["item_text"].str.contains(
        "粗纱|玻纤纱|玻璃纤维纱", regex=True, na=False
    )

    seg_roving = seg[seg["is_roving"]].copy()
    seg_roving = seg_roving[seg_roving["instrument"].isin(instruments)]
    seg_roving = seg_roving.dropna(subset=["instrument", "report_period"])
    # 去除完全重复记录，避免重复求和
    seg_roving = seg_roving.drop_duplicates(
        subset=[
            "instrument",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "segment_sales",
        ]
    )
    if not seg_roving.empty:
        seg_rev = (
            seg_roving.groupby(["instrument", "report_period"], as_index=False)[
                "segment_sales"
            ]
            .sum(min_count=1)
            .rename(columns={"segment_sales": "roving_rev"})
        )
    else:
        seg_rev = pd.DataFrame(
            columns=["instrument", "report_period", "roving_rev"]
        )

    roving_instruments = (
        sorted(seg_rev["instrument"].unique().tolist()) if not seg_rev.empty else []
    )

    # 粗纱收入占比宽表，默认 NaN
    share_wide = pd.DataFrame(
        index=pd.Index(dates_needed, name="date"),
        columns=instruments,
        dtype=float,
    )

    if roving_instruments:
        # 财报实际披露日期：用于确定观察日已公告的最新报告期
        iss = df["AShareIssuingDatePredict"][
            required_columns["AShareIssuingDatePredict"]
        ].copy()
        iss["instrument"] = iss["s_info_windcode"].astype(str)
        iss["report_period"] = pd.to_datetime(iss["report_period"], errors="coerce")
        iss["seg_avail_date"] = pd.to_datetime(
            iss["s_stm_actual_issuingdate"], errors="coerce"
        )
        iss = iss[iss["instrument"].isin(roving_instruments)]
        iss = iss.dropna(subset=["instrument", "report_period", "seg_avail_date"])

        if not iss.empty:
            # 同一证券同一报告期若有多个实际披露日期，保守取最晚日期
            iss_period = (
                iss.groupby(["instrument", "report_period"], as_index=False)[
                    "seg_avail_date"
                ]
                .max()
            )

            # 对每个观察日、每个有粗纱分部历史的证券，确定已公告的最新报告期
            fin_index = pd.MultiIndex.from_product(
                [dates_needed, roving_instruments], names=["date", "instrument"]
            )
            fin_panel = fin_index.to_frame(index=False)
            fin_panel = fin_panel.sort_values(["date", "instrument"]).reset_index(
                drop=True
            )

            iss_period_sorted = iss_period.sort_values(
                ["seg_avail_date", "instrument", "report_period"]
            ).reset_index(drop=True)

            fin_panel = pd.merge_asof(
                fin_panel,
                iss_period_sorted,
                left_on="date",
                right_on="seg_avail_date",
                by="instrument",
                direction="backward",
            )

            # 仅取最新报告期对应的粗纱分部收入；若该报告期无粗纱分部，则为 NaN
            seg_rev_sorted = seg_rev.sort_values(
                ["instrument", "report_period"]
            ).reset_index(drop=True)
            fin_panel = fin_panel.merge(
                seg_rev_sorted,
                on=["instrument", "report_period"],
                how="left",
            )

            # 营业总收入：合并报表口径，按实际公告日取观察日可得的最新版本
            inc = df["AShareIncome"][required_columns["AShareIncome"]].copy()
            inc["instrument"] = inc["s_info_windcode"].astype(str)
            inc["report_period"] = pd.to_datetime(
                inc["report_period"], errors="coerce"
            )
            inc["actual_ann_dt"] = pd.to_datetime(
                inc["actual_ann_dt"], errors="coerce"
            )
            inc["total_rev"] = pd.to_numeric(inc["tot_oper_rev"], errors="coerce")

            # Wind AShareIncome 合并报表枚举：408001000
            inc["statement_type"] = (
                inc["statement_type"]
                .astype("string")
                .str.strip()
                .str.replace(r"\.0$", "", regex=True)
            )
            inc = inc[inc["instrument"].isin(roving_instruments)]
            inc = inc[inc["statement_type"] == "408001000"]
            inc = inc.dropna(
                subset=["instrument", "report_period", "actual_ann_dt", "total_rev"]
            )

            inc_versions = inc[
                ["instrument", "report_period", "actual_ann_dt", "total_rev"]
            ].copy()
            # 同一证券同一报告期同一公告日若有多条记录，取确定性的一条
            inc_versions = inc_versions.sort_values(
                ["actual_ann_dt", "instrument", "report_period", "total_rev"]
            ).drop_duplicates(
                subset=["instrument", "report_period", "actual_ann_dt"],
                keep="last",
            )
            inc_versions_sorted = inc_versions.sort_values(
                ["actual_ann_dt", "instrument", "report_period"]
            ).reset_index(drop=True)

            # 对已有最新报告期的行，按证券、报告期和观察日取可得的营业总收入版本
            fin_panel = fin_panel.reset_index(drop=True)
            fin_panel["_row_id"] = range(len(fin_panel))
            valid_period_mask = fin_panel["report_period"].notna()

            fin_valid = fin_panel[valid_period_mask].copy()
            fin_invalid = fin_panel[~valid_period_mask].copy()
            fin_invalid["total_rev"] = float("nan")

            if not fin_valid.empty:
                fin_valid = fin_valid.sort_values(
                    ["date", "instrument", "report_period"]
                ).reset_index(drop=True)
                fin_valid = pd.merge_asof(
                    fin_valid,
                    inc_versions_sorted,
                    left_on="date",
                    right_on="actual_ann_dt",
                    by=["instrument", "report_period"],
                    direction="backward",
                )
                fin_panel = pd.concat(
                    [fin_valid, fin_invalid], ignore_index=True
                ).sort_values("_row_id")
            else:
                fin_panel = fin_invalid.sort_values("_row_id")

            fin_panel = fin_panel.reset_index(drop=True)

            # SAFE_DIVIDE：分母 > 0 且分子非缺失
            fin_panel["share"] = float("nan")
            share_mask = (
                fin_panel["total_rev"].notna()
                & (fin_panel["total_rev"] > 0)
                & fin_panel["roving_rev"].notna()
            )
            fin_panel.loc[share_mask, "share"] = (
                fin_panel.loc[share_mask, "roving_rev"]
                / fin_panel.loc[share_mask, "total_rev"]
            )
            fin_panel["share"] = fin_panel["share"].replace(
                [float("inf"), float("-inf")], float("nan")
            )

            share_pivot = fin_panel.pivot(
                index="date", columns="instrument", values="share"
            )
            share_pivot = share_pivot.reindex(
                index=dates_needed, columns=roving_instruments
            )
            share_pivot.index.name = "date"

            share_wide.loc[:, roving_instruments] = share_pivot

    # 确保宽表对齐
    share_wide = share_wide.reindex(index=dates_needed, columns=instruments)
    share_wide.index.name = "date"
    ret_wide = ret_wide.reindex(index=dates_needed, columns=instruments)
    ret_wide.index.name = "date"

    # peer 集合：粗纱收入占比 > 0 且 20 日收益有效
    peer_eligible = share_wide.gt(0) & ret_wide.notna()

    # 计算剔除自身后的 peer 等权平均收益
    peer_ret = ret_wide.where(peer_eligible)
    peer_ret_filled = peer_ret.fillna(0.0)
    total_sum = peer_ret.sum(axis=1, skipna=True)
    total_count = peer_eligible.sum(axis=1)

    peer_sum = peer_ret_filled.rsub(total_sum, axis=0)
    peer_count = peer_eligible.astype(int).rsub(total_count, axis=0)

    # 有效 peer 数少于 2 时返回缺失
    peer_count_valid = peer_count.where(peer_count >= 2)
    avg_peer = peer_sum / peer_count_valid
    avg_peer = avg_peer.where(peer_count >= 2)
    avg_peer = avg_peer.replace([float("inf"), float("-inf")], float("nan"))

    # 自身 20 日收益必须有效；因子 = 收入占比 × 剔除自身后的 peer 平均收益
    self_valid = ret_wide.notna()
    factor_wide = share_wide * avg_peer
    factor_wide = factor_wide.where(
        self_valid & share_wide.notna() & (peer_count >= 2)
    )
    factor_wide = factor_wide.replace([float("inf"), float("-inf")], float("nan"))
    factor_wide.index.name = "date"

    # 输出 2020-01-01 起的交易日
    factor_out = factor_wide.loc[output_dates].reset_index()
    factor_out = factor_out.melt(
        id_vars="date", var_name="instrument", value_name="factor"
    )
    factor_out = factor_out[["date", "instrument", "factor"]]
    factor_out = factor_out.sort_values(["date", "instrument"]).reset_index(drop=True)

    return factor_out
