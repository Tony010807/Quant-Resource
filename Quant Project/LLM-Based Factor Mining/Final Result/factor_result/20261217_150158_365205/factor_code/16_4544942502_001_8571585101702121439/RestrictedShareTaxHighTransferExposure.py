# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：个人限售股解禁数据若未区分持有人类型，以全部限售股解禁规模作为个人限售股暴露的上界代理；该假设可能高估部分机构限售股的影响。
# 假设/待确认：送转比例取观察日前最近一次已公告方案，未公告记0；公告日按实际披露日对齐，避免使用未来信息。
# 假设/待确认：事件日信号仅用于识别税负变化边际暴露，不表示当日必然发生减持或送转；政策实施前该机制不适用，缺失保留。
# 假设/待确认：总股本取观察日可得最新股本，若缺失则当日不计算。
# 假设/待确认：未使用日历填充、插值或机械衰减；无公告日信号为0。

import pandas as pd


def compute_RestrictedShareTaxHighTransferExposure(df):
    """
    限售股转让税负高送转暴露因子。

    因子公式：
        (UNLOCK_SHARES / TOTAL_SHARES) * (1 + BONUS_SHARES_PER_SHARE) * EVENT_DAY

    其中：
    - UNLOCK_SHARES 为观察日最近一次已公告且尚未实施的限售股解禁股数；
    - TOTAL_SHARES 为观察日可得的最新总股本；
    - BONUS_SHARES_PER_SHARE 为观察日前最近一次已公告送转比例，单位股/股，无送转公告记 0；
    - EVENT_DAY 在观察日恰有送转或限售股解禁公告时为 1，否则为 0。

    仅使用 Wind 原始表字段，不使用未来可得数据，不猜测枚举状态。
    返回 date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareFreeFloatCalendar": [
            "s_info_windcode",
            "ann_dt",
            "s_info_listdate",
            "s_share_lst",
        ],
        "AShareDividend": [
            "s_info_windcode",
            "s_div_prelandate",
            "s_div_preanndt",
            "ann_dt",
            "report_period",
            "stk_dvd_per_sh",
            "s_div_bonusrate",
            "s_div_conversedrate",
            "s_div_progress",
            "is_changed",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "tot_shr_today",
        ],
        "AShareCalendar": [
            "trade_days",
        ],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须为包含 Wind 原始表的字典。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少原始表：{table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"原始表 {table} 缺少字段：{missing}")

    def _to_date(series):
        """将 Wind 日期、日期字符串或 YYYYMMDD 数值统一转为日频 Timestamp。"""
        if pd.api.types.is_datetime64_any_dtype(series):
            return pd.to_datetime(series, errors="coerce").dt.normalize()

        if pd.api.types.is_numeric_dtype(series):
            num = pd.to_numeric(series, errors="coerce")
            s = num.astype("Int64").astype("string")
            return pd.to_datetime(s, format="%Y%m%d", errors="coerce").dt.normalize()

        s = series.astype("string").str.strip()
        out = pd.to_datetime(s, format="%Y%m%d", errors="coerce")
        mask = out.isna() & s.notna()
        if mask.any():
            out2 = pd.to_datetime(s.where(mask), errors="coerce", format="mixed")
            out = out.copy()
            out.loc[mask] = out2
        return out.dt.normalize()

    def _clean_code(series):
        """统一证券代码为字符串并去首尾空格。"""
        return series.astype("string").str.strip()

    def _latest_active_unlock(event_rows, unlock_events):
        """
        对事件行求最近一次已公告且尚未实施的限售股解禁股数。

        event_rows 包含 _row_id、date、instrument。
        unlock_events 包含 instrument、ann_dt、listdate、unlock_shares。
        按公告日从近到远回退，直到找到 listdate > date 的最近公告。
        缺少解禁日或解禁股数时保留 NaN。
        """
        left = event_rows[["_row_id", "date", "instrument"]].copy()
        if left.empty:
            return pd.DataFrame(columns=["_row_id", "unlock_state"])

        right = unlock_events[["instrument", "ann_dt", "listdate", "unlock_shares"]].copy()
        right = right.dropna(subset=["instrument", "ann_dt"]).copy()
        if right.empty:
            out = left.copy()
            out["unlock_state"] = float("nan")
            return out[["_row_id", "unlock_state"]]

        # 同一证券同一公告日只保留一个确定性版本：优先保留有效解禁日、较晚解禁日。
        right = right.sort_values(
            ["instrument", "ann_dt", "listdate"], na_position="first"
        )
        right = right.drop_duplicates(["instrument", "ann_dt"], keep="last")

        state = pd.Series(
            data=float("nan"),
            index=left["_row_id"].to_numpy(),
            dtype="float64",
        )

        # 第一次向前查找：观察日之前最近一次公告。
        r0 = right.rename(
            columns={
                "ann_dt": "cand_ann_dt",
                "listdate": "cand_listdate",
                "unlock_shares": "cand_unlock",
            }
        )[["instrument", "cand_ann_dt", "cand_listdate", "cand_unlock"]]

        left_sorted = left.sort_values(["date", "instrument"])
        r0_sorted = r0.sort_values(["cand_ann_dt", "instrument"])

        merged = pd.merge_asof(
            left_sorted,
            r0_sorted,
            left_on="date",
            right_on="cand_ann_dt",
            by="instrument",
            direction="backward",
            allow_exact_matches=True,
        )

        valid0 = (
            merged["cand_ann_dt"].notna()
            & merged["cand_listdate"].notna()
            & (merged["cand_listdate"] > merged["date"])
        )
        if valid0.any():
            ids0 = merged.loc[valid0, "_row_id"].to_numpy()
            vals0 = pd.to_numeric(
                merged.loc[valid0, "cand_unlock"], errors="coerce"
            ).to_numpy()
            state.loc[ids0] = vals0

        # 最近一次公告已实施时，继续向更早公告回退。
        invalid0 = (
            merged["cand_ann_dt"].notna()
            & merged["cand_listdate"].notna()
            & (merged["cand_listdate"] <= merged["date"])
        )

        if not invalid0.any():
            out = left[["_row_id"]].copy()
            out["unlock_state"] = out["_row_id"].map(state)
            return out[["_row_id", "unlock_state"]]

        cur = merged.loc[
            invalid0,
            ["_row_id", "date", "instrument", "cand_ann_dt", "cand_listdate", "cand_unlock"],
        ].copy()

        right_prev = right.rename(
            columns={
                "ann_dt": "prev_ann_dt",
                "listdate": "prev_listdate",
                "unlock_shares": "prev_unlock",
            }
        )[["instrument", "prev_ann_dt", "prev_listdate", "prev_unlock"]]
        right_prev = right_prev.sort_values(["prev_ann_dt", "instrument"])

        while not cur.empty:
            left2 = cur.sort_values(["cand_ann_dt", "instrument"])
            m2 = pd.merge_asof(
                left2,
                right_prev,
                left_on="cand_ann_dt",
                right_on="prev_ann_dt",
                by="instrument",
                direction="backward",
                allow_exact_matches=False,
            )

            valid2 = (
                m2["prev_ann_dt"].notna()
                & m2["prev_listdate"].notna()
                & (m2["prev_listdate"] > m2["date"])
            )
            if valid2.any():
                ids2 = m2.loc[valid2, "_row_id"].to_numpy()
                vals2 = pd.to_numeric(
                    m2.loc[valid2, "prev_unlock"], errors="coerce"
                ).to_numpy()
                state.loc[ids2] = vals2

            cont_mask = (
                m2["prev_ann_dt"].notna()
                & m2["prev_listdate"].notna()
                & (m2["prev_listdate"] <= m2["date"])
            )
            if cont_mask.any():
                cur = m2.loc[
                    cont_mask,
                    ["_row_id", "date", "instrument", "prev_ann_dt", "prev_listdate", "prev_unlock"],
                ].copy()
                cur = cur.rename(
                    columns={
                        "prev_ann_dt": "cand_ann_dt",
                        "prev_listdate": "cand_listdate",
                        "prev_unlock": "cand_unlock",
                    }
                )
            else:
                cur = cur.iloc[0:0].copy()

        out = left[["_row_id"]].copy()
        out["unlock_state"] = out["_row_id"].map(state)
        return out[["_row_id", "unlock_state"]]

    # 交易日历：严格使用传入的 A 股交易日历，从 2020-01-01 起。
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    cal["trade_days"] = _to_date(cal["trade_days"])
    obs_dates = cal["trade_days"].dropna().drop_duplicates().sort_values()
    obs_dates = obs_dates[obs_dates >= pd.Timestamp("2020-01-01")]
    if obs_dates.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    obs_dates = obs_dates.reset_index(drop=True)

    # 总股本及 A 股证券范围。
    eod = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()
    eod = eod.loc[eod["s_info_windcode"].notna()].copy()
    eod["instrument"] = _clean_code(eod["s_info_windcode"])
    eod["trade_dt"] = _to_date(eod["trade_dt"])
    eod["tot_shr_today"] = pd.to_numeric(eod["tot_shr_today"], errors="coerce")
    eod = eod.dropna(subset=["instrument", "trade_dt"]).copy()
    eod = eod.sort_values(["trade_dt", "instrument"])
    eod = eod.drop_duplicates(["trade_dt", "instrument"], keep="last")

    if eod.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    first_last = (
        eod.groupby("instrument", as_index=False)
        .agg(first_dt=("trade_dt", "min"), last_dt=("trade_dt", "max"))
    )
    first_last = first_last[
        (first_last["last_dt"] >= obs_dates.min())
        & (first_last["first_dt"] <= obs_dates.max())
    ].copy()

    if first_last.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    instruments = first_last["instrument"].drop_duplicates().sort_values().tolist()

    # 构造日频面板：在每个证券首个和末个可得总股本记录之间保留交易日。
    panel = pd.MultiIndex.from_product(
        [obs_dates.tolist(), instruments],
        names=["date", "instrument"],
    ).to_frame(index=False)

    panel = panel.merge(first_last, on="instrument", how="left")
    panel = panel[
        (panel["date"] >= panel["first_dt"]) & (panel["date"] <= panel["last_dt"])
    ].copy()
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)
    panel["_row_id"] = panel.index

    # 取观察日可得的最新总股本：按日期向后取最近一笔总股本记录。
    eod_shares = eod[["trade_dt", "instrument", "tot_shr_today"]].copy()
    eod_shares = eod_shares.sort_values(["trade_dt", "instrument"])

    panel = pd.merge_asof(
        panel.sort_values(["date", "instrument"]),
        eod_shares,
        left_on="date",
        right_on="trade_dt",
        by="instrument",
        direction="backward",
    )

    # 限售股解禁事件。
    ul_raw = df["AShareFreeFloatCalendar"][
        required_columns["AShareFreeFloatCalendar"]
    ].copy()
    ul_raw = ul_raw.loc[ul_raw["s_info_windcode"].notna()].copy()
    ul_raw["instrument"] = _clean_code(ul_raw["s_info_windcode"])
    ul_raw["ann_dt"] = _to_date(ul_raw["ann_dt"])
    ul_raw["listdate"] = _to_date(ul_raw["s_info_listdate"])
    ul_raw["unlock_shares"] = pd.to_numeric(ul_raw["s_share_lst"], errors="coerce")

    ul_events = ul_raw.dropna(subset=["instrument", "ann_dt"]).copy()
    if not ul_events.empty:
        ul_events = ul_events.sort_values(
            ["instrument", "ann_dt", "listdate"], na_position="first"
        )
        ul_events = ul_events[
            ["instrument", "ann_dt", "listdate", "unlock_shares"]
        ].copy()
    else:
        ul_events = pd.DataFrame(
            columns=["instrument", "ann_dt", "listdate", "unlock_shares"]
        )

    # 送转公告事件及最近一次送转比例。
    div_raw = df["AShareDividend"][required_columns["AShareDividend"]].copy()
    div_raw = div_raw.loc[div_raw["s_info_windcode"].notna()].copy()
    div_raw["instrument"] = _clean_code(div_raw["s_info_windcode"])

    # 送转预案公告日作为送转公告日；ann_dt 字段保留但不用于替代预案公告日。
    div_raw["div_ann_dt"] = _to_date(div_raw["s_div_prelandate"])
    div_raw["report_period"] = _to_date(div_raw["report_period"])

    # Wind 口径：stk_dvd_per_sh 为每股送股，s_div_conversedrate 为每 10 股转增比例。
    # 两个分量分别按缺失记 0 后再相加，避免一个分量缺失导致整体缺失。
    stk_ps = pd.to_numeric(div_raw["stk_dvd_per_sh"], errors="coerce").fillna(0.0)
    conv_ps = (
        pd.to_numeric(div_raw["s_div_conversedrate"], errors="coerce").fillna(0.0)
        / 10.0
    )
    div_raw["bonus_ps"] = stk_ps + conv_ps

    # 仅送转比例大于 0 的记录视为真正的送转公告，纯现金分红不参与事件和最近送转比例。
    div_events = div_raw.dropna(subset=["instrument", "div_ann_dt"]).copy()
    div_events = div_events.loc[div_events["bonus_ps"] > 0].copy()
    if not div_events.empty:
        div_events = div_events.sort_values(
            ["instrument", "div_ann_dt", "report_period"], na_position="first"
        )
        div_events = div_events[
            ["instrument", "div_ann_dt", "bonus_ps"]
        ].copy()
    else:
        div_events = pd.DataFrame(
            columns=["instrument", "div_ann_dt", "bonus_ps"]
        )

    # 最近一次已公告送转比例，按公告日向后取最近值；无送转公告记 0。
    if not div_events.empty:
        div_state = div_events.sort_values(
            ["instrument", "div_ann_dt", "bonus_ps"], na_position="first"
        )
        div_state = div_state.drop_duplicates(
            ["instrument", "div_ann_dt"], keep="last"
        )
        div_state = div_state[["instrument", "div_ann_dt", "bonus_ps"]].rename(
            columns={"bonus_ps": "recent_bonus_ps"}
        )

        panel = pd.merge_asof(
            panel.sort_values(["date", "instrument"]),
            div_state.sort_values(["div_ann_dt", "instrument"]),
            left_on="date",
            right_on="div_ann_dt",
            by="instrument",
            direction="backward",
        )
    else:
        panel["div_ann_dt"] = pd.NaT
        panel["recent_bonus_ps"] = float("nan")

    panel["bonus_state"] = pd.to_numeric(panel["recent_bonus_ps"], errors="coerce")
    panel.loc[panel["div_ann_dt"].isna(), "bonus_state"] = 0.0

    # 事件日：送转公告日或限售股解禁公告日与观察日相同。
    event_frames = []
    if not ul_events.empty:
        event_frames.append(
            ul_events[["instrument", "ann_dt"]]
            .rename(columns={"ann_dt": "date"})
            .drop_duplicates()
        )
    if not div_events.empty:
        event_frames.append(
            div_events[["instrument", "div_ann_dt"]]
            .rename(columns={"div_ann_dt": "date"})
            .drop_duplicates()
        )

    if event_frames:
        event_pairs = pd.concat(event_frames, ignore_index=True)
        event_pairs = event_pairs.drop_duplicates(["date", "instrument"])
        event_pairs["event_flag"] = 1
    else:
        event_pairs = pd.DataFrame(columns=["date", "instrument", "event_flag"])

    panel = panel.merge(event_pairs, on=["date", "instrument"], how="left")
    panel["event_flag"] = panel["event_flag"].fillna(0).astype(int)

    # 仅事件行需要精确求最近一次未实施解禁股数；非事件行因子为 0。
    event_mask = panel["event_flag"].eq(1)

    if (not ul_events.empty) and event_mask.any():
        event_rows = panel.loc[event_mask, ["_row_id", "date", "instrument"]].copy()
        unlock_state_df = _latest_active_unlock(event_rows, ul_events)
        panel = panel.merge(unlock_state_df, on="_row_id", how="left")
    else:
        panel["unlock_state"] = float("nan")

    # 因子计算：非事件日为 0；事件日若所需输入缺失则为 NaN。
    panel["factor"] = 0.0

    denom = pd.to_numeric(panel["tot_shr_today"], errors="coerce")
    unlock_val = pd.to_numeric(panel["unlock_state"], errors="coerce")
    bonus_val = pd.to_numeric(panel["bonus_state"], errors="coerce")

    valid_calc = (
        denom.notna()
        & (denom != 0)
        & unlock_val.notna()
        & bonus_val.notna()
    )
    calc = (unlock_val / denom) * (1.0 + bonus_val)
    calc = calc.where(valid_calc)
    panel.loc[event_mask, "factor"] = calc.loc[event_mask]

    # 非有限值转为 NaN。
    factor = pd.to_numeric(panel["factor"], errors="coerce")
    factor = factor.where(
        factor.notna()
        & (factor > -float("inf"))
        & (factor < float("inf"))
    )
    panel["factor"] = factor

    panel = panel.loc[panel["date"] >= pd.Timestamp("2020-01-01")].copy()
    result = panel[["date", "instrument", "factor"]].copy()
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)
    result = result.drop_duplicates(["date", "instrument"]).reset_index(drop=True)

    return result
