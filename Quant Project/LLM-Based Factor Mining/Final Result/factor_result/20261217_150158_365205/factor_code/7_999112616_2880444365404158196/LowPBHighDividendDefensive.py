# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：股息率由最新已公告分红与当日价格计算，若上游只提供已更新到观察日的估值字段则直接使用；分红政策变化可能使该字段具有低频更新成分。
# 假设/待确认：PB<=0视为缺失，避免负净资产股票获得错误低估值高分。
# 假设/待确认：不设行业、规模或指数成分限制；所有具备有效PB和股息率的股票按统一规则比较。
# 假设/待确认：排名为同日横截面百分位，缺失股票不参与排名。

import pandas as pd


def compute_LowPBHighDividendDefensive(df):
    """
    计算低PB高股息防御因子。

    因子定义：
        rank(-PB) + rank(DIVIDEND_YIELD)

    其中：
    - PB 使用 AShareEODDerivativeIndicator.s_val_pb_new；
    - DIVIDEND_YIELD 使用 AShareEODDerivativeIndicator.s_price_div_dps；
    - PB <= 0 视为缺失；
    - 每个排名均为同日横截面百分位排名，忽略缺失值，并列使用平均秩；
    - 最终仅保留同时具备有效正 PB 和有效股息率的股票；
    - 仅输出 2020-01-01 起的 A 股交易日。

    参数
    ----
    df : dict
        键为 Wind 原始表名，值为对应原始记录的 DataFrame。

    返回
    ----
    pandas.DataFrame
        恰好包含 date、instrument、factor 三列，按日期和证券排序。
    """
    required_columns = {
        "AShareEODDerivativeIndicator": [
            "s_info_windcode",
            "trade_dt",
            "s_val_pb_new",
            "s_price_div_dps",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查所需表和字段是否齐备
    for table, cols in required_columns.items():
        if table not in df:
            raise ValueError(f"缺少表: {table}")
        missing_cols = [c for c in cols if c not in df[table].columns]
        if missing_cols:
            raise ValueError(f"表 {table} 缺少列: {missing_cols}")

    # 独立工作表，避免修改传入数据
    cal = df["AShareCalendar"][required_columns["AShareCalendar"]].copy()
    ind = df["AShareEODDerivativeIndicator"][
        required_columns["AShareEODDerivativeIndicator"]
    ].copy()

    # 交易日历处理
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates(subset=["trade_days"])
    cal = cal[cal["trade_days"] >= pd.Timestamp("2020-01-01")]
    cal = cal.sort_values("trade_days").rename(columns={"trade_days": "date"})

    if cal.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 日频估值与股息率数据处理
    ind["trade_dt"] = pd.to_datetime(ind["trade_dt"], errors="coerce").dt.normalize()
    ind = ind.dropna(subset=["trade_dt", "s_info_windcode"])
    ind["s_info_windcode"] = ind["s_info_windcode"].astype(str).str.strip()
    ind = ind[ind["s_info_windcode"] != ""]

    ind = ind.rename(
        columns={
            "trade_dt": "date",
            "s_info_windcode": "instrument",
            "s_val_pb_new": "pb",
            "s_price_div_dps": "div_yield",
        }
    )

    ind["pb"] = pd.to_numeric(ind["pb"], errors="coerce")
    ind["div_yield"] = pd.to_numeric(ind["div_yield"], errors="coerce")

    # 非有限值转为缺失
    ind["pb"] = ind["pb"].where(ind["pb"].abs() != float("inf"))
    ind["div_yield"] = ind["div_yield"].where(ind["div_yield"].abs() != float("inf"))

    # 严格限定在交易日历覆盖的 A 股交易日
    data = ind.merge(cal[["date"]], on="date", how="inner")

    if data.empty:
        return pd.DataFrame(columns=["date", "instrument", "factor"])

    # 保证每个交易日和证券最多一行
    data = data.drop_duplicates()
    data = data.sort_values(
        ["date", "instrument", "pb", "div_yield"], na_position="last"
    )
    data = data.drop_duplicates(subset=["date", "instrument"], keep="first")

    # 至少保留一个操作数非缺失的记录，减少无意义行
    data = data[data["pb"].notna() | data["div_yield"].notna()].copy()

    # PB <= 0 视为缺失；rank(-PB) 中，-PB 越大代表 PB 越低
    data["neg_pb_operand"] = -data["pb"].where(data["pb"] > 0)
    data["div_operand"] = data["div_yield"]

    # 同日横截面百分位排名，忽略缺失值，并列使用平均秩
    data["rank_neg_pb"] = data.groupby("date", sort=False)["neg_pb_operand"].rank(
        method="average", ascending=True, pct=True
    )
    data["rank_div"] = data.groupby("date", sort=False)["div_operand"].rank(
        method="average", ascending=True, pct=True
    )

    data["factor"] = data["rank_neg_pb"] + data["rank_div"]

    # 最终股票池：有效正 PB 且有效股息率，且两个排名均可得
    valid = (
        (data["pb"] > 0)
        & data["div_yield"].notna()
        & data["factor"].notna()
    )

    result = data.loc[valid, ["date", "instrument", "factor"]].copy()
    result["factor"] = result["factor"].where(result["factor"].abs() != float("inf"))
    result = result.dropna(subset=["factor"])
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result[["date", "instrument", "factor"]]
