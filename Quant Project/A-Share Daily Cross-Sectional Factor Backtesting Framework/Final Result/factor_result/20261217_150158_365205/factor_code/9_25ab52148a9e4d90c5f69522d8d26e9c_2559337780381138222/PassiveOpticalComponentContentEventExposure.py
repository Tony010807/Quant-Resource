# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：无源器件产品收入可能未单独披露，未披露则缺失。
# 假设/待确认：公告关键词分类为上游数据准备，不使用固定公司名单。
# 假设/待确认：原文“弹性显著高于传统可插拔”的相对倍数不进入公式，只保留收入占比与事件计数的乘积。
# 假设/待确认：事件计数仅覆盖个股公告，行业级事件未转化为个股公告时不进入信号。

import pandas as pd


def _to_date(series):
    """将输入列统一转为日期（去除时分秒），无法解析的转为 NaT。"""
    return pd.to_datetime(series, errors="coerce").dt.normalize()


def _to_code(series):
    """将证券代码统一转为去空格的字符串型，保留缺失值。"""
    return series.astype("string").str.strip()


def _build_seg_state_events(seg_version):
    """
    根据分部收入版本表，生成每个证券在每次 opdate 后的最新报告期状态。

    seg_version 的列：
        instrument, report_period, opdate, passive_revenue

    返回列：
        instrument, event_date, current_report_period, passive_revenue
    """
    if seg_version.empty:
        return pd.DataFrame(
            columns=[
                "instrument",
                "event_date",
                "current_report_period",
                "passive_revenue",
            ]
        )

    records = []
    for inst, g in seg_version.groupby("instrument", sort=False):
        g = g.sort_values(["opdate", "report_period"], kind="stable")
        current_rep = pd.NaT
        current_passive = float("nan")

        for opdate, rows in g.groupby("opdate", sort=True):
            max_rep = rows["report_period"].max()

            if pd.isna(current_rep) or max_rep > current_rep:
                # 出现更新的报告期，则切换到该报告期，并使用该报告期在当日可见的版本
                current_rep = max_rep
                current_passive = rows.loc[
                    rows["report_period"] == max_rep, "passive_revenue"
                ].iloc[0]
            elif max_rep == current_rep:
                # 同一报告期的更新版本，更新其被动收入
                current_passive = rows.loc[
                    rows["report_period"] == current_rep, "passive_revenue"
                ].iloc[0]
            # else: 当日仅出现更旧报告期的更新，对当前最新报告期状态无影响

            records.append(
                {
                    "instrument": inst,
                    "event_date": opdate,
                    "current_report_period": current_rep,
                    "passive_revenue": current_passive,
                }
            )

    return pd.DataFrame(records)


def _build_fin_state_events(seg_state_events, inc_ver):
    """
    将分部状态与营业收入状态合并，生成每个事件日的：
        passive_revenue, total_operating_revenue

    对每个证券，按事件日推进：
    - 分部状态取最近一次分部事件后的最新报告期及其被动收入；
    - 营业收入取当前最新报告期在事件日当时已公告的最新合并报表营业收入。
    """
    if seg_state_events.empty and inc_ver.empty:
        return pd.DataFrame(
            columns=[
                "instrument",
                "event_date",
                "passive_revenue",
                "total_operating_revenue",
            ]
        )

    seg_groups = (
        {inst: g for inst, g in seg_state_events.groupby("instrument")}
        if not seg_state_events.empty
        else {}
    )
    inc_groups = (
        {inst: g for inst, g in inc_ver.groupby("instrument")}
        if not inc_ver.empty
        else {}
    )

    all_inst = sorted(set(seg_groups.keys()) | set(inc_groups.keys()))
    records = []

    for inst in all_inst:
        seg_g = seg_groups.get(inst)
        inc_g = inc_groups.get(inst)

        if seg_g is not None and not seg_g.empty:
            seg_g = seg_g.sort_values("event_date", kind="stable")
            seg_rows = list(
                seg_g[
                    ["event_date", "current_report_period", "passive_revenue"]
                ].itertuples(index=False, name=None)
            )
        else:
            seg_rows = []

        if inc_g is not None and not inc_g.empty:
            inc_g = inc_g.sort_values("event_date", kind="stable")
            inc_rows = list(
                inc_g[
                    ["event_date", "report_period", "total_operating_revenue"]
                ].itertuples(index=False, name=None)
            )
        else:
            inc_rows = []

        dates = []
        if seg_rows:
            dates.extend([r[0] for r in seg_rows])
        if inc_rows:
            dates.extend([r[0] for r in inc_rows])

        union_dates = sorted(set(dates))
        seg_idx = 0
        inc_idx = 0
        current_rep = pd.NaT
        current_passive = float("nan")
        inc_dict = {}

        for dt in union_dates:
            while seg_idx < len(seg_rows) and seg_rows[seg_idx][0] <= dt:
                _, current_rep, current_passive = seg_rows[seg_idx]
                seg_idx += 1

            while inc_idx < len(inc_rows) and inc_rows[inc_idx][0] <= dt:
                _, rep, rev = inc_rows[inc_idx]
                inc_dict[rep] = rev
                inc_idx += 1

            if pd.isna(current_rep):
                denom = float("nan")
            else:
                denom = inc_dict.get(current_rep, float("nan"))

            records.append(
                {
                    "instrument": inst,
                    "event_date": dt,
                    "passive_revenue": current_passive,
                    "total_operating_revenue": denom,
                }
            )

    return pd.DataFrame(records)


def _align_fin_state_to_obs(fin_state_events, obs_dates, universe):
    """
    将财务事件状态按证券对齐到日频观察日。

    对每个观察日，取 event_date <= 观察日 的最近一次状态。
    保留事件状态中的 NaN，不能用前值覆盖。
    """
    if fin_state_events.empty:
        records = []
        dates_arr = obs_dates.to_numpy()
        for inst in universe:
            records.append(
                pd.DataFrame(
                    {
                        "date": dates_arr,
                        "instrument": inst,
                        "passive_revenue": float("nan"),
                        "total_operating_revenue": float("nan"),
                    }
                )
            )
        if records:
            return pd.concat(records, ignore_index=True)
        return pd.DataFrame(
            columns=[
                "date",
                "instrument",
                "passive_revenue",
                "total_operating_revenue",
            ]
        )

    fin_groups = {inst: g for inst, g in fin_state_events.groupby("instrument")}
    obs_dates_index = pd.DatetimeIndex(obs_dates)
    dates_arr = obs_dates.to_numpy()
    records = []

    for inst in universe:
        g = fin_groups.get(inst)

        if g is None or g.empty:
            passive = pd.Series(float("nan"), index=range(len(obs_dates)))
            denom = pd.Series(float("nan"), index=range(len(obs_dates)))
        else:
            g = g.sort_values("event_date", kind="stable")
            event_dates_idx = pd.DatetimeIndex(g["event_date"])
            pos = event_dates_idx.searchsorted(obs_dates_index, side="right") - 1

            passive_vals = g["passive_revenue"].reset_index(drop=True)
            denom_vals = g["total_operating_revenue"].reset_index(drop=True)

            passive = passive_vals.reindex(pos).reset_index(drop=True)
            denom = denom_vals.reindex(pos).reset_index(drop=True)

        records.append(
            pd.DataFrame(
                {
                    "date": dates_arr,
                    "instrument": inst,
                    "passive_revenue": passive.to_numpy(),
                    "total_operating_revenue": denom.to_numpy(),
                }
            )
        )

    return pd.concat(records, ignore_index=True)


def compute_PassiveOpticalComponentContentEventExposure(df):
    """
    被动光器件内容事件暴露因子。

    因子公式：
        PASSIVE_OPTICAL_EVENT_COUNT
        * SAFE_DIVIDE(PASSIVE_OPTICAL_SEGMENT_REVENUE, TOTAL_OPERATING_REVENUE)

    具体口径：
    - PASSIVE_OPTICAL_EVENT_COUNT：个股公告标题匹配 FAU、MPO、保偏光纤、光纤阵列、
      光无源器件、NPO、CPO、光引擎、订单、中标、认证、扩产等关键词的公告条数；
      公告日收盘后可得，次一交易日生效；无匹配为 0。
    - PASSIVE_OPTICAL_SEGMENT_REVENUE：最近一期已披露主营业务构成中，FAU、MPO、
      保偏光纤、光纤阵列、光无源器件等光无源器件相关产品收入合计；
      未披露相关分部则缺失。
    - TOTAL_OPERATING_REVENUE：同一报告期合并报表营业收入合计，按公告日对齐；
      缺失或零则信号缺失。

    返回列：date、instrument、factor。仅输出 2020-01-01 起的 A 股交易日。
    """
    required_columns = {
        "AShareAnnInf": ["s_info_windcode", "ann_dt", "n_info_title"],
        "AShareSalesSegment": [
            "s_info_windcode",
            "report_period",
            "s_segment_item",
            "s_segment_sales",
            "opdate",
        ],
        "AShareIncome": [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "oper_rev",
            "opdate",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise ValueError("df 必须是表名到 DataFrame 的字典")

    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少输入表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise ValueError(f"表 {table} 缺少列: {missing}")

    empty_output = pd.DataFrame(
        {
            "date": pd.Series(dtype="datetime64[ns]"),
            "instrument": pd.Series(dtype="object"),
            "factor": pd.Series(dtype="float64"),
        }
    )

    # ------------------------------------------------------------------
    # 1. 交易日历与观察日
    # ------------------------------------------------------------------
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = _to_date(cal["trade_days"])
    cal = (
        cal.dropna(subset=["trade_days"])
        .drop_duplicates()
        .sort_values("trade_days", kind="stable")
        .reset_index(drop=True)
    )
    if cal.empty:
        return empty_output

    start_date = pd.Timestamp("2020-01-01")
    obs_dates = (
        cal.loc[cal["trade_days"] >= start_date, "trade_days"]
        .drop_duplicates()
        .sort_values(kind="stable")
        .reset_index(drop=True)
    )
    if obs_dates.empty:
        return empty_output

    cal_dates = pd.DatetimeIndex(cal["trade_days"])

    # ------------------------------------------------------------------
    # 2. 证券范围：由输入表中出现的证券代码并集确定
    # ------------------------------------------------------------------
    code_parts = []
    for table, col in [
        ("AShareAnnInf", "s_info_windcode"),
        ("AShareSalesSegment", "s_info_windcode"),
        ("AShareIncome", "s_info_windcode"),
    ]:
        s = _to_code(df[table][col]).dropna().astype(str)
        code_parts.append(s)

    universe = pd.Index(
        pd.concat(code_parts, ignore_index=True).dropna().unique()
    ).sort_values()
    if universe.empty:
        return empty_output
    universe = universe.astype(str)

    # ------------------------------------------------------------------
    # 3. 公告事件计数：公告日收盘后可得，次一交易日生效
    # ------------------------------------------------------------------
    ann = df["AShareAnnInf"][
        ["s_info_windcode", "ann_dt", "n_info_title"]
    ].copy()
    ann["instrument"] = _to_code(ann["s_info_windcode"])
    ann["ann_dt"] = _to_date(ann["ann_dt"])
    ann["n_info_title"] = ann["n_info_title"].astype("string").fillna("")
    ann = ann.dropna(subset=["instrument", "ann_dt"]).copy()
    ann["instrument"] = ann["instrument"].astype(str)

    # 仅保留光无源相关及定义中明确列出的公告关键词，避免泛化“无源器件”引入非光无源公告
    ann_pattern = (
        r"FAU|MPO|保偏光纤|光纤阵列|光无源器件|"
        r"NPO|CPO|光引擎|订单|中标|认证|扩产"
    )
    ann_match_mask = ann["n_info_title"].str.contains(
        ann_pattern, case=False, regex=True, na=False
    )
    ann_match = ann.loc[ann_match_mask, ["instrument", "ann_dt"]].copy()

    if not ann_match.empty:
        ann_match = ann_match.sort_values("ann_dt", kind="stable").reset_index(
            drop=True
        )
        ann_dates_idx = pd.DatetimeIndex(ann_match["ann_dt"])
        pos = cal_dates.searchsorted(ann_dates_idx, side="right")
        valid = pos < len(cal_dates)
        ann_match = ann_match.loc[valid].copy()
        pos = pos[valid]
        ann_match["effective_date"] = cal_dates[pos]

        event_counts = (
            ann_match.groupby(["effective_date", "instrument"])
            .size()
            .reset_index(name="event_count")
            .rename(columns={"effective_date": "date"})
        )
        event_counts = event_counts[
            (event_counts["date"] >= obs_dates.min())
            & (event_counts["date"] <= obs_dates.max())
        ].copy()
    else:
        event_counts = pd.DataFrame(
            columns=["date", "instrument", "event_count"]
        )

    # ------------------------------------------------------------------
    # 4. 分部收入：最近一期已披露主营业务构成中的光无源器件收入
    # ------------------------------------------------------------------
    seg = df["AShareSalesSegment"][
        ["s_info_windcode", "report_period", "s_segment_item", "s_segment_sales", "opdate"]
    ].copy()
    seg["instrument"] = _to_code(seg["s_info_windcode"])
    seg["report_period"] = _to_date(seg["report_period"])
    seg["opdate"] = _to_date(seg["opdate"])
    seg["s_segment_sales"] = pd.to_numeric(
        seg["s_segment_sales"], errors="coerce"
    )
    seg["s_segment_item"] = seg["s_segment_item"].astype("string").fillna("")
    seg = seg.dropna(subset=["instrument", "report_period", "opdate"]).copy()
    seg["instrument"] = seg["instrument"].astype(str)

    seg = seg.drop_duplicates(
        subset=[
            "instrument",
            "report_period",
            "opdate",
            "s_segment_item",
            "s_segment_sales",
        ]
    )

    # 光无源器件相关分部关键词：
    # 显式包含 FAU/MPO/保偏光纤/光纤阵列/光无源器件；
    # 或“无源器件”与光/光纤/FAU/MPO/保偏/阵列上下文同时出现。
    seg_explicit = seg["s_segment_item"].str.contains(
        r"FAU|MPO|保偏光纤|光纤阵列|光无源器件",
        case=False,
        regex=True,
        na=False,
    )
    seg_generic_optical = (
        seg["s_segment_item"].str.contains(
            r"无源器件", case=False, regex=True, na=False
        )
        & seg["s_segment_item"].str.contains(
            r"光|光纤|FAU|MPO|保偏|阵列",
            case=False,
            regex=True,
            na=False,
        )
    )
    seg["is_passive"] = seg_explicit | seg_generic_optical
    seg["passive_value"] = seg["s_segment_sales"].where(seg["is_passive"])

    if seg.empty:
        seg_version = pd.DataFrame(
            columns=[
                "instrument",
                "report_period",
                "opdate",
                "passive_revenue",
            ]
        )
    else:
        seg_version = (
            seg.groupby(
                ["instrument", "report_period", "opdate"], as_index=False
            )
            .agg(
                passive_count=("is_passive", "sum"),
                passive_valid=("passive_value", "count"),
                passive_revenue=("passive_value", "sum"),
            )
        )
        # 未披露匹配分部，或匹配分部收入存在缺失时，保留缺失
        seg_version["passive_revenue"] = seg_version["passive_revenue"].where(
            (seg_version["passive_count"] > 0)
            & (seg_version["passive_valid"] == seg_version["passive_count"])
        )
        seg_version = seg_version[
            ["instrument", "report_period", "opdate", "passive_revenue"]
        ]

    seg_state_events = _build_seg_state_events(seg_version)

    # ------------------------------------------------------------------
    # 5. 营业收入：合并报表口径，按公告日对齐
    # ------------------------------------------------------------------
    inc = df["AShareIncome"][
        [
            "s_info_windcode",
            "report_period",
            "ann_dt",
            "statement_type",
            "oper_rev",
            "opdate",
        ]
    ].copy()
    inc["instrument"] = _to_code(inc["s_info_windcode"])
    inc["report_period"] = _to_date(inc["report_period"])
    inc["ann_dt"] = _to_date(inc["ann_dt"])
    inc["oper_rev"] = pd.to_numeric(inc["oper_rev"], errors="coerce")
    inc["statement_type"] = (
        inc["statement_type"]
        .astype("string")
        .str.strip()
        .str.replace(r"\.0+$", "", regex=True)
    )

    # Wind 合并报表口径
    inc = inc[inc["statement_type"] == "408001000"].copy()
    inc = inc.dropna(
        subset=["instrument", "report_period", "ann_dt", "oper_rev"]
    ).copy()
    inc["instrument"] = inc["instrument"].astype(str)
    inc = inc.drop_duplicates(
        subset=["instrument", "report_period", "ann_dt", "oper_rev"]
    )

    if inc.empty:
        inc_ver = pd.DataFrame(
            columns=[
                "instrument",
                "report_period",
                "event_date",
                "total_operating_revenue",
            ]
        )
    else:
        # 已限定合并报表口径；同一证券、报告期、公告日若仍有多条相同口径记录，
        # 用 max 仅作确定性去重，不跨报表口径混合。
        inc_ver = (
            inc.groupby(
                ["instrument", "report_period", "ann_dt"], as_index=False
            )["oper_rev"]
            .max()
            .rename(
                columns={
                    "ann_dt": "event_date",
                    "oper_rev": "total_operating_revenue",
                }
            )
        )
        inc_ver = inc_ver[
            [
                "instrument",
                "report_period",
                "event_date",
                "total_operating_revenue",
            ]
        ]

    # ------------------------------------------------------------------
    # 6. 合并分部状态与营业收入状态
    # ------------------------------------------------------------------
    fin_state_events = _build_fin_state_events(seg_state_events, inc_ver)

    # ------------------------------------------------------------------
    # 7. 按证券对齐到日频观察日
    # ------------------------------------------------------------------
    state_panel = _align_fin_state_to_obs(
        fin_state_events, obs_dates, universe
    )

    # ------------------------------------------------------------------
    # 8. 合并公告事件计数，无匹配为 0
    # ------------------------------------------------------------------
    state_panel["instrument"] = state_panel["instrument"].astype(str)
    event_counts["instrument"] = event_counts["instrument"].astype(str)

    state_panel = state_panel.merge(
        event_counts, on=["date", "instrument"], how="left"
    )
    state_panel["event_count"] = (
        state_panel["event_count"].fillna(0).astype(float)
    )

    # ------------------------------------------------------------------
    # 9. 计算因子：事件数 * SAFE_DIVIDE(被动收入, 营业收入)
    # ------------------------------------------------------------------
    denominator = state_panel["total_operating_revenue"]
    ratio = state_panel["passive_revenue"] / denominator.where(denominator > 0)
    factor = state_panel["event_count"].astype(float) * ratio

    factor = pd.to_numeric(factor, errors="coerce")
    factor = factor.mask(factor.abs() == float("inf"), float("nan"))

    out = state_panel[["date", "instrument", "factor"]].copy()
    out["factor"] = factor
    out["date"] = pd.to_datetime(out["date"])
    out["instrument"] = out["instrument"].astype(str)
    out = out.sort_values(["date", "instrument"], kind="stable").reset_index(
        drop=True
    )

    return out
