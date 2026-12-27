# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：以个股自身过去252个交易日市销率TTM中位数作为估值锚，替代原文未系统披露的16倍目标P/S与历史NTM P/S区间中枢，属于研究约定。
# 假设/待确认：以市销率TTM（TTM实际营业收入口径）替代原文的27E预测营业收入口径，因一致预测营业收入字段可得性未在表索引中确认；两者同为价格/销售倍数口径，仅期限不同。
# 假设/待确认：原文的估值修复判断隐含销售基本面不恶化；本因子未引入排除该情形的可观测条件，低P/S相对自身历史可能来自基本面恶化（价值陷阱），该局限如实标记而不做额外剔除。
# 假设/待确认：市销率TTM由数据源按统一口径（总市值/最近四个季度已公告营业收入）计算；若同一股票历史上口径发生切换，按数据源实际版本使用，不做人工拼接或回填。
# 假设/待确认：市销率TTM为负或缺失（无收入、负收入或财务未披露）时比值缺乏经济意义，当日信号记为缺失。
# 假设/待确认：停牌日若无当日行情记录则不产生观测；窗口按该股自身实际交易日序列计数，不按自然日填充。
# 假设/待确认：候选表中具体物理字段名与数据类型需在Wind_Mapping阶段核对；若该表未提供市销率TTM字段，可按同一口径以日行情收盘价、总股本与TTM营业收入（如AShareEODPrices结合股本与TTM营收来源）在映射阶段落地，不改变本公式的分子分母结构与比较口径。

import pandas as pd


def compute_PSMultipleHistoryDiscount(df):
    """
    计算 PSMultipleHistoryDiscount 因子。

    因子公式：
        factor = 1 - PS_TTM / TS_MEDIAN(PS_TTM, 252)

    其中：
        PS_TTM 为个股交易日市销率 TTM（倍），仅当其为有限正值时有效；
        TS_MEDIAN 为每只股票按自身实际交易日序列（含当日）过去 252 个交易日内
        PS_TTM 有限正值的滚动中位数，min_periods=120；
        当前 PS_TTM 缺失或非正时，因子为 NaN。

    输出：
        DataFrame，包含 date、instrument、factor 三列。仅保留 2020-01-01 起的
        A 股交易日中实际存在的日度记录行，不按交易日历对证券进行笛卡尔补齐；
        每个交易日和证券最多一行，缺失与窗口不足自然保留为 NaN。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_ps_ttm",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表与列是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise KeyError(f"缺少表: {table}")
        missing = [c for c in cols if c not in df[table].columns]
        if missing:
            raise KeyError(f"表 {table} 缺少列: {missing}")

    # 复制数据，保持传入数据不变
    deriv = df["AShareEODDerivativeIndicator"].copy()
    cal = df["AShareCalendar"].copy()

    # 日期解析
    deriv["trade_dt"] = pd.to_datetime(deriv["trade_dt"], errors="coerce")
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce")

    # 删除无效日期与证券代码
    deriv = deriv.dropna(subset=["trade_dt", "s_info_windcode"]).copy()
    cal = cal.dropna(subset=["trade_days"]).copy()

    empty_result = pd.DataFrame(columns=["date", "instrument", "factor"])
    if deriv.empty or cal.empty:
        return empty_result

    start_date = pd.Timestamp("2020-01-01")

    # 仅使用 2020-01-01 及之后的日度记录
    deriv = deriv[deriv["trade_dt"] >= start_date].copy()
    if deriv.empty:
        return empty_result

    # 使用传入交易日历确定观察范围
    max_date = deriv["trade_dt"].max()
    trade_days = (
        cal.loc[
            (cal["trade_days"] >= start_date) & (cal["trade_days"] <= max_date),
            "trade_days",
        ]
        .drop_duplicates()
        .sort_values()
        .reset_index(drop=True)
    )
    if trade_days.empty:
        return empty_result

    # 仅保留实际存在于 A 股交易日历中的日度记录行
    deriv = deriv[deriv["trade_dt"].isin(trade_days)].copy()
    if deriv.empty:
        return empty_result

    # 重命名为中间列
    deriv = deriv.rename(
        columns={
            "s_info_windcode": "instrument",
            "trade_dt": "date",
            "s_val_ps_ttm": "ps_ttm",
        }
    )

    # 类型转换与清洗
    deriv["instrument"] = deriv["instrument"].astype(str)
    deriv["ps_ttm"] = pd.to_numeric(deriv["ps_ttm"], errors="coerce")
    deriv["ps_ttm"] = deriv["ps_ttm"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 仅 PS_TTM 为有限正值时有效；非正值与缺失值置 NaN，不进入中位数窗口
    deriv["ps_ttm"] = deriv["ps_ttm"].where(deriv["ps_ttm"] > 0, float("nan"))

    # 按证券自身交易日序列排序并去重，确保每个交易日和证券最多一行
    deriv = (
        deriv.sort_values(["instrument", "date"])
        .drop_duplicates(subset=["instrument", "date"], keep="first")
        .reset_index(drop=True)
    )

    # 按证券分组、按交易日排序计算过去 252 个交易日滚动中位数，min_periods=120
    deriv["median_ps"] = deriv.groupby("instrument")["ps_ttm"].transform(
        lambda s: s.rolling(window=252, min_periods=120).median()
    )

    # 计算因子：1 - PS_TTM / 历史中位数
    deriv["factor"] = 1.0 - deriv["ps_ttm"] / deriv["median_ps"]
    deriv["factor"] = deriv["factor"].replace(
        [float("inf"), float("-inf")], float("nan")
    )

    # 直接以实际存在的日度记录行作为输出对象，不按日历补齐
    result = (
        deriv[["date", "instrument", "factor"]]
        .sort_values(["date", "instrument"])
        .reset_index(drop=True)
    )
    return result
