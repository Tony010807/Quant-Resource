# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：数据中心收入占比依赖公司主营构成披露，未披露的股票不覆盖。
# 假设/待确认：用产业链A股组合日收益率作为资本开支需求代理，不是实际云厂商资本开支或项目招标数据，可能包含市场情绪。
# 假设/待确认：20个交易日窗口为研究约定；排除待计算股票自身；缺失不填充。
# 假设/待确认：代理组合仅作公共基准，个股差异来自各自收入占比。

import pandas as pd

def compute_DataCenterCapexExposure(df):
    """
    计算数据中心资本开支敞口因子。

    公式:
        DATACENTER_REVENUE_SHARE * SUM_20D(DATACENTER_CAPEX_PROXY_DAILY_RETURN)

    说明:
        - DATACENTER_REVENUE_SHARE 来自 AShareSalesSegment，取最新可得的
          数据中心/IDC 相关业务收入占主营业务收入的比例，按财报公告日对齐。
        - DATACENTER_CAPEX_PROXY_DAILY_RETURN 为数据中心、IDC、服务器、温控等
          产业链 A 股等权组合日收益率，排除待计算股票自身。
        - 20 个 A 股交易日滚动求和，min_periods=20，窗口内缺失则不计算。
        - 仅输出 2020-01-01 起的 A 股交易日日频因子；未披露收入占比的股票不覆盖。
    """
    required_columns = {
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_itemcode",
            "s_segment_sales",
            "opdate",
            "crncy_code",
        ],
        "AShareEODPrices": ["s_info_windcode", "trade_dt", "s_dq_adjclose"],
        "AShareConseption": [
            "s_info_windcode",
            "wind_sec_code",
            "wind_sec_name",
            "entry_dt",
            "remove_dt",
            "cur_sign",
        ],
        "AShareCalendar": ["trade_days"],
    }

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列: {missing}")

    # ------------------------------------------------------------------
    # 1. 交易日历
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["date"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = (
        cal.dropna(subset=["date"])
        .drop_duplicates(subset=["date"])
        .sort_values("date")
        .reset_index(drop=True)
    )
    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ------------------------------------------------------------------
    # 2. 价格与日收益率
    # ------------------------------------------------------------------
    px = df["AShareEODPrices"].copy()
    px["instrument"] = px["s_info_windcode"].astype(str)
    px["date"] = pd.to_datetime(px["trade_dt"], errors="coerce").dt.normalize()
    px["adjclose"] = pd.to_numeric(px["s_dq_adjclose"], errors="coerce")
    px = px.dropna(subset=["instrument", "date"])
    px = px[px["adjclose"].notna() & (px["adjclose"] > 0)]
    px = (
        px.sort_values(["instrument", "date", "adjclose"])
        .drop_duplicates(subset=["instrument", "date"], keep="last")
    )
    if px.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    px = px.merge(cal[["date"]], on="date", how="inner")
    px = px.sort_values(["instrument", "date"]).reset_index(drop=True)

    active = (
        px.groupby("instrument", as_index=False)["date"]
        .agg(first_date="min", last_date="max")
    )

    price_wide = px.pivot_table(
        index="date", columns="instrument", values="adjclose", aggfunc="last"
    )
    price_wide = price_wide.reindex(cal["date"].values)
    price_wide.index.name = "date"
    price_wide.columns.name = "instrument"

    # 按日历重索引后计算 pct_change，确保只在相邻 A 股交易日均有价格时得到日收益
    ret_wide = price_wide.pct_change(fill_method=None)
    ret_long = ret_wide.stack(dropna=False).rename("ret").reset_index()
    ret_long["instrument"] = ret_long["instrument"].astype(str)
    ret_long = ret_long.sort_values(["date", "instrument"]).reset_index(drop=True)

    # ------------------------------------------------------------------
    # 3. 产业链代理组合：数据中心、IDC、服务器、温控等 A 股等权日收益率
    # ------------------------------------------------------------------
    cons = df["AShareConseption"].copy()
    cons["instrument"] = cons["s_info_windcode"].astype(str)
    cons["concept_name"] = cons["wind_sec_name"].astype(str)
    cons["entry_date"] = pd.to_datetime(cons["entry_dt"], errors="coerce").dt.normalize()
    cons["remove_date"] = pd.to_datetime(cons["remove_dt"], errors="coerce").dt.normalize()

    keyword_mask = cons["concept_name"].str.contains(
        "数据中心|IDC|服务器|温控", case=False, regex=True, na=False
    )
    cons = cons[keyword_mask].dropna(subset=["instrument", "entry_date"])

    if cons.empty:
        mem = pd.DataFrame(columns=["instrument", "date"])
        proxy_base = pd.DataFrame(
            columns=["date", "sum_ret", "count_ret", "proxy_full"]
        )
    else:
        cons = cons[["instrument", "entry_date", "remove_date"]].drop_duplicates()
        cons["_key"] = 1
        cal_tmp = cal[["date"]].copy()
        cal_tmp["_key"] = 1
        mem = cons.merge(cal_tmp, on="_key", how="inner")
        mem = mem[
            (mem["date"] >= mem["entry_date"])
            & (mem["remove_date"].isna() | (mem["date"] < mem["remove_date"]))
        ]
        mem = mem[["instrument", "date"]].drop_duplicates()

        if mem.empty:
            proxy_base = pd.DataFrame(
                columns=["date", "sum_ret", "count_ret", "proxy_full"]
            )
        else:
            mem_ret = mem.merge(
                ret_long[["date", "instrument", "ret"]],
                on=["date", "instrument"],
                how="inner",
            )
            if mem_ret.empty:
                proxy_base = pd.DataFrame(
                    columns=["date", "sum_ret", "count_ret", "proxy_full"]
                )
            else:
                proxy_base = (
                    mem_ret.groupby("date", as_index=False)["ret"]
                    .agg(sum_ret="sum", count_ret="count")
                )
                proxy_base["proxy_full"] = (
                    proxy_base["sum_ret"] / proxy_base["count_ret"]
                )
                proxy_base.loc[
                    proxy_base["count_ret"] == 0, "proxy_full"
                ] = float("nan")

    # 将代理组合收益对齐到每个股票-交易日，并排除待计算股票自身
    panel = ret_long[["date", "instrument", "ret"]].copy()
    panel = panel.merge(proxy_base, on="date", how="left")

    if not mem.empty:
        panel = panel.merge(
            mem.assign(is_member=True), on=["date", "instrument"], how="left"
        )
    else:
        panel["is_member"] = False

    panel["is_member"] = panel["is_member"].fillna(False).astype(bool)
    panel["proxy_ret"] = panel["proxy_full"]

    adj_mask = panel["is_member"] & panel["ret"].notna()
    adj_den = panel["count_ret"] - 1
    adj_num = panel["sum_ret"] - panel["ret"]
    valid_adj = adj_mask & (adj_den > 0)
    panel.loc[valid_adj, "proxy_ret"] = (
        adj_num[valid_adj] / adj_den[valid_adj]
    )
    panel.loc[adj_mask & (adj_den <= 0), "proxy_ret"] = float("nan")

    # ------------------------------------------------------------------
    # 4. 20 日滚动累计代理收益率
    # ------------------------------------------------------------------
    panel = panel.sort_values(["instrument", "date"]).reset_index(drop=True)
    panel["capex_sum_20d"] = (
        panel.groupby("instrument", sort=False)["proxy_ret"]
        .rolling(20, min_periods=20)
        .sum()
        .reset_index(level=0, drop=True)
    )

    # ------------------------------------------------------------------
    # 5. 数据中心/IDC 收入占比
    # ------------------------------------------------------------------
    seg = df["AShareSalesSegment"].copy()
    seg["instrument"] = seg["s_info_windcode"].astype(str)
    seg["report_period"] = pd.to_datetime(
        seg["report_period"], errors="coerce"
    ).dt.normalize()
    seg["opdate"] = pd.to_datetime(seg["opdate"], errors="coerce").dt.normalize()
    seg["sales"] = pd.to_numeric(seg["s_segment_sales"], errors="coerce")
    seg["currency"] = seg["crncy_code"].astype(str)
    seg["item"] = seg["s_segment_item"].astype(str)
    seg = seg.dropna(subset=["instrument", "report_period", "opdate"])
    seg = seg[seg["sales"].notna()]

    if seg.empty:
        rev_events = pd.DataFrame(
            columns=["opdate", "instrument", "revenue_share"]
        )
    else:
        seg["is_dc"] = seg["item"].str.contains(
            "数据中心|IDC", case=False, regex=True, na=False
        )
        grp_cols = ["instrument", "report_period", "opdate", "currency"]

        denom = (
            seg.groupby(grp_cols, dropna=False)["sales"]
            .sum()
            .rename("total_sales")
            .reset_index()
        )
        num = (
            seg[seg["is_dc"]]
            .groupby(grp_cols, dropna=False)["sales"]
            .agg(dc_sales="sum", dc_count="count")
            .reset_index()
        )
        rev = denom.merge(num, on=grp_cols, how="left")
        rev["dc_sales"] = rev["dc_sales"].fillna(0.0)
        rev["dc_count"] = rev["dc_count"].fillna(0)
        rev["revenue_share"] = rev["dc_sales"] / rev["total_sales"]
        rev.loc[rev["dc_count"] <= 0, "revenue_share"] = float("nan")
        rev.loc[
            rev["total_sales"].isna() | (rev["total_sales"] == 0),
            "revenue_share",
        ] = float("nan")

        # 同一报告期若有多币种，不混合单位，设为缺失
        count_cur = rev.groupby(
            ["instrument", "report_period", "opdate"]
        )["currency"].transform("nunique")
        rev.loc[count_cur > 1, "revenue_share"] = float("nan")

        rev = (
            rev.sort_values(
                ["instrument", "report_period", "opdate", "currency"]
            )
            .drop_duplicates(
                subset=["instrument", "report_period", "opdate"], keep="last"
            )
        )

        rev_valid = rev.dropna(subset=["revenue_share"]).copy()
        if rev_valid.empty:
            rev_events = pd.DataFrame(
                columns=["opdate", "instrument", "revenue_share"]
            )
        else:
            # 同一公告日若有多个报告期，取最新报告期
            rev_valid = (
                rev_valid.sort_values(
                    ["instrument", "opdate", "report_period"]
                )
                .drop_duplicates(subset=["instrument", "opdate"], keep="last")
            )
            rev_events = rev_valid[
                ["opdate", "instrument", "revenue_share"]
            ].copy()

    # ------------------------------------------------------------------
    # 6. 按公告日对齐收入占比并计算因子
    # ------------------------------------------------------------------
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    if rev_events.empty:
        panel["revenue_share"] = float("nan")
    else:
        rev_events = rev_events.sort_values(
            ["opdate", "instrument"]
        ).reset_index(drop=True)
        panel = pd.merge_asof(
            panel,
            rev_events,
            left_on="date",
            right_on="opdate",
            by="instrument",
            direction="backward",
        )

    # 未披露收入占比的股票不覆盖；有披露后沿用到下一次披露
    panel = panel[panel["revenue_share"].notna()].copy()

    panel["factor"] = panel["revenue_share"] * panel["capex_sum_20d"]
    panel["factor"] = pd.to_numeric(panel["factor"], errors="coerce")
    panel["factor"] = panel["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # ------------------------------------------------------------------
    # 7. 限定输出范围：2020-01-01 起，且每只股票在其价格数据首末日期之间
    # ------------------------------------------------------------------
    out = panel[["date", "instrument", "factor"]].copy()
    out = out.merge(active, on="instrument", how="inner")
    out = out[
        (out["date"] >= out["first_date"])
        & (out["date"] <= out["last_date"])
    ]
    out = out[out["date"] >= pd.Timestamp("2020-01-01")]
    out = out.drop(columns=["first_date", "last_date"])
    out = (
        out.drop_duplicates(subset=["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return out
