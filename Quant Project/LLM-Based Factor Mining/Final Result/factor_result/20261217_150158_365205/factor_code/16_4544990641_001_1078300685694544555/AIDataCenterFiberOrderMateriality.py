# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文未给出订单金额的标准化提取规则；研究约定以公司公告/重大合同中明确披露的AI数据中心光纤/MPO订单金额为准，无法识别或未披露取0。
# 假设/待确认：订单公告为低频事件，日频变化来自观察日总市值分母；总市值是衡量订单相对公司价值大小的必要变量，不是填充或无关变量。
# 假设/待确认：公告按盘后可得，观察日只使用截至上一交易日盘后已公开信息，避免前视。
# 假设/待确认：总市值缺失或非正时该股当日不计算；未上市、停牌或窗口不足保留缺失。
# 假设/待确认：订单金额不保证未来全部确认收入，存在交付、客户认证和收入确认节奏风险。
# 假设/待确认：不限定行业或固定股票池，任何具备相关公告和市值的股票按同一规则计算；零值表示无有效公告，不代表公司无相关业务。
# 假设/待确认：公告文本识别可能漏识别或口径不一致，覆盖可能稀疏。

import pandas as pd
import re


_AMOUNT_RE = re.compile(
    r"(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>亿元|万元|亿|万|元)"
)


def _extract_order_amount(text):
    """
    从公告文本中保守提取订单/合同金额。

    仅当金额附近同时出现订单类关键词和光纤/MPO类关键词时采纳；
    无法识别时返回 None，由上层按“无有效公告取 0”处理。
    """
    if not isinstance(text, str) or not text:
        return None

    amounts = []
    for match in _AMOUNT_RE.finditer(text):
        # 排除美元、港元等非人民币口径，避免把“亿美元”等误识别为人民币元。
        after = text[match.end():match.end() + 3]
        if after.startswith(("美元", "港元", "欧元", "日元")):
            continue

        num_str = match.group("num").replace(",", "")
        try:
            num = float(num_str)
        except (TypeError, ValueError):
            continue

        unit = match.group("unit")
        if unit in ("亿元", "亿"):
            multiplier = 1e8
        elif unit in ("万元", "万"):
            multiplier = 1e4
        else:
            multiplier = 1.0

        amount = num * multiplier
        if amount <= 0:
            continue

        # 使用金额附近上下文确认这是订单/合同类金额，且与光纤/MPO相关。
        ctx_start = max(0, match.start() - 100)
        ctx_end = min(len(text), match.end() + 100)
        ctx = text[ctx_start:ctx_end]

        has_order_word = re.search(r"订单|合同|中标|采购", ctx, flags=re.IGNORECASE)
        has_product_word = re.search(r"光纤|MPO", ctx, flags=re.IGNORECASE)
        if has_order_word and has_product_word:
            amounts.append(amount)

    if not amounts:
        return None
    # 同一公告若出现多个候选金额，取最大候选作为该公告的有效订单金额。
    return max(amounts)


def compute_AIDataCenterFiberOrderMateriality(df):
    """
    计算 AI 数据中心光纤/MPO 订单金额相对总市值的因子。

    因子公式：
        SAFE_DIV(AI_DC_ORDER_AMOUNT, TOTAL_MARKET_CAP)

    其中：
    - AI_DC_ORDER_AMOUNT：按公告盘后可得，观察日使用截至上一交易日盘后最近有效公告金额；
      无有效公告时按假设取 0。输入未提供订单完成状态，因此以最近有效公告金额作为快照，
      不额外推断完成状态。
    - TOTAL_MARKET_CAP：观察日收盘总市值，来源于 AShareEODDerivativeIndicator.s_val_mv。
      缺失或非正时当日因子为 NaN。

    返回：
        date、instrument、factor 三列的日频 DataFrame。
    """
    required_columns = {
        "AShareAnnInf": [
            "s_info_windcode",
            "ann_dt",
            "n_info_title",
            "n_info_ftxt",
            "n_info_fcode",
        ],
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_mv",
        ],
        "AShareCalendar": ["trade_days"],
    }

    if not isinstance(df, dict):
        raise TypeError("df 必须是按表名索引的字典。")

    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少输入表：{table}")
        if not isinstance(df[table], pd.DataFrame):
            raise TypeError(f"{table} 必须是 DataFrame。")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"{table} 缺少字段：{missing}")

    # 使用独立工作表，避免修改传入数据。
    ann = df["AShareAnnInf"].copy()
    eod = df["AShareEODDerivativeIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    start_date = pd.Timestamp("2020-01-01")

    # ----------------------------
    # 1. 交易日历
    # ----------------------------
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = (
        cal.dropna(subset=["trade_days"])
        .drop_duplicates(subset=["trade_days"])
        .sort_values("trade_days")
        .reset_index(drop=True)
    )

    cal_all = cal.rename(columns={"trade_days": "date"})
    cal_out = cal_all[cal_all["date"] >= start_date].copy()

    if cal_out.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ----------------------------
    # 2. 日行情总市值
    # ----------------------------
    eod["trade_dt"] = pd.to_datetime(eod["trade_dt"], errors="coerce").dt.normalize()
    eod["s_info_windcode"] = eod["s_info_windcode"].astype("string")
    eod = eod.dropna(subset=["s_info_windcode", "trade_dt"])

    # 只保留交易日历中的行情日期。
    eod = eod[eod["trade_dt"].isin(cal_all["date"])].copy()
    eod["s_val_mv"] = pd.to_numeric(eod["s_val_mv"], errors="coerce")
    eod = eod.rename(columns={"s_info_windcode": "instrument", "trade_dt": "date"})

    # 同一证券同一交易日若有多条重复记录，确定性聚合，不依赖输入顺序。
    eod = (
        eod.groupby(["instrument", "date"], as_index=False)["s_val_mv"]
        .max()
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    if eod[eod["date"] >= start_date].empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 每只股票的首末观察区间：上市前不输出，退市后不扩展。
    intervals = (
        eod.groupby("instrument")["date"]
        .agg(["min", "max"])
        .reset_index()
    )
    intervals = intervals[intervals["max"] >= start_date].copy()
    intervals["first_obs"] = intervals["min"].clip(lower=start_date)
    intervals["last_obs"] = intervals["max"]

    # 在首末观察日之间补齐每个交易日；停牌或缺失行情日保留为缺失。
    panel = cal_out.merge(
        intervals[["instrument", "first_obs", "last_obs"]],
        how="cross",
    )
    panel = panel[
        (panel["date"] >= panel["first_obs"]) & (panel["date"] <= panel["last_obs"])
    ]
    panel = (
        panel[["date", "instrument"]]
        .drop_duplicates(subset=["date", "instrument"])
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )

    if panel.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # ----------------------------
    # 3. 公告事件与订单金额
    # ----------------------------
    ann["ann_dt"] = pd.to_datetime(ann["ann_dt"], errors="coerce").dt.normalize()
    ann["s_info_windcode"] = ann["s_info_windcode"].astype("string")
    ann = ann.dropna(subset=["s_info_windcode", "ann_dt"]).copy()
    ann["instrument"] = ann["s_info_windcode"]

    title = ann["n_info_title"].fillna("").astype(str)
    full_text = ann["n_info_ftxt"].fillna("").astype(str)
    text = title + " " + full_text

    # 按定义识别 AI 数据中心光纤/MPO 订单类公告：数据中心 + 光纤/MPO + 订单/合同类词。
    mask = text.str.contains(r"数据中心", case=False, regex=True, na=False)
    mask &= text.str.contains(r"光纤|MPO", case=False, regex=True, na=False)
    mask &= text.str.contains(r"订单|合同|中标|采购", case=False, regex=True, na=False)

    event_candidates = ann.loc[mask, ["instrument", "ann_dt"]].copy()
    event_candidates["text"] = text.loc[mask]
    event_candidates["amount"] = [
        _extract_order_amount(t) for t in event_candidates["text"]
    ]

    event_candidates = event_candidates[
        event_candidates["amount"].notna() & (event_candidates["amount"] > 0)
    ].copy()

    if not event_candidates.empty:
        # 公告日盘后可得，映射到公告日之后的下一个交易日。
        event_candidates = event_candidates.sort_values("ann_dt").reset_index(drop=True)
        cal_map = (
            cal_all[["date"]]
            .rename(columns={"date": "avail_date"})
            .sort_values("avail_date")
            .reset_index(drop=True)
        )

        mapped = pd.merge_asof(
            event_candidates,
            cal_map,
            left_on="ann_dt",
            right_on="avail_date",
            direction="forward",
            allow_exact_matches=False,
        )
        mapped = mapped.dropna(subset=["avail_date"])

        # 同一证券同一可用日期若有多条公告，取最近公告；同日取金额较大候选。
        mapped = mapped.sort_values(
            ["instrument", "avail_date", "ann_dt", "amount"],
            kind="mergesort",
        )
        mapped = mapped.drop_duplicates(
            subset=["instrument", "avail_date"],
            keep="last",
        )

        events = (
            mapped[["instrument", "avail_date", "amount"]]
            .sort_values(["avail_date", "instrument"])
            .reset_index(drop=True)
        )

        panel_sorted = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

        panel = pd.merge_asof(
            panel_sorted,
            events,
            left_on="date",
            right_on="avail_date",
            by="instrument",
            direction="backward",
        )

        # 无有效公告时按假设取 0；有公告后沿用最近有效公告金额快照。
        panel["AI_DC_ORDER_AMOUNT"] = panel["amount"].fillna(0.0)
        panel = panel.drop(columns=["amount", "avail_date"], errors="ignore")
    else:
        panel["AI_DC_ORDER_AMOUNT"] = 0.0

    # ----------------------------
    # 4. 合并总市值并计算因子
    # ----------------------------
    panel = panel.merge(eod, on=["instrument", "date"], how="left")

    numerator = pd.to_numeric(panel["AI_DC_ORDER_AMOUNT"], errors="coerce")
    denominator = pd.to_numeric(panel["s_val_mv"], errors="coerce")

    # denominator <= 0 或缺失时返回 NaN。
    factor = numerator / denominator.where(denominator > 0)
    factor = factor.replace([float("inf"), -float("inf")], float("nan"))

    panel["factor"] = factor

    out = panel[["date", "instrument", "factor"]].copy()
    out = out[out["date"] >= start_date]
    out = out.dropna(subset=["date", "instrument"])
    out = (
        out.sort_values(["date", "instrument"])
        .drop_duplicates(subset=["date", "instrument"])
        .reset_index(drop=True)
    )

    return out
