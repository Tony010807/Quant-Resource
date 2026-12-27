# 逻辑构造；使用配套 Wind SQL 的输出。
# 假设/待确认：原文目标价下调是单次预测修正，本文用20个交易日一致目标价变化率作为日频代理，属于研究约定。
# 假设/待确认：一致目标价按观察日实际可得版本对齐，不使用未来修正值回填。
# 假设/待确认：覆盖机构数为0或目标价缺失时该股当日不计算，不填充。
# 假设/待确认：目标价前值为0或负时视为缺失。
# 假设/待确认：未考虑评级、覆盖机构数变化等，仅用目标价修正。
# 假设/待确认：分析师报告为事件驱动，非固定低频；无新报告时信号可连续同值。
# 假设/待确认：不构成对任何公司的推荐。

import pandas as pd


def compute_AnalystTargetPriceRevision(df):
    """
    计算一致目标价 20 个交易日变化率因子。

    因子定义：
        factor = SAFE_DIVIDE(CONSENSUS_TARGET_PRICE,
                            LAG(CONSENSUS_TARGET_PRICE, 20)) - 1

    口径说明：
    1. 一致目标价按观察日实际可得的最新一致预测版本对齐，使用 opdate 作为可得时间。
    2. 同一股票同一 opdate 存在多条记录时，按 rating_dt 选择较新的版本；不使用未来数据。
    3. 最新可得版本的覆盖机构数等于 0 或目标价缺失时，该股当日一致目标价记缺失，
       且该股票-日期记录不进入最终输出；覆盖机构数为空值按未知处理，不因空值删除有效目标价。
    4. LAG 按股票分组、按交易日排序后取 20 个交易日前值，窗口不足保留缺失。
    5. 目标价前值为 0 或负值时按缺失处理；分母缺失或为 0 时因子为缺失。
    6. 输出 2020-01-01 起的 A 股交易日日频面板，每交易日和证券最多一行。
    """

    required_columns = {
        "AShareStockRatingConsus": [
            "s_info_windcode",
            "rating_dt",
            "opdate",
            "opmode",
            "s_est_price",
            "s_est_priceinstnum",
        ],
        "AShareCalendar": ["trade_days"],
    }

    # 检查输入表及字段是否齐备
    if not isinstance(df, dict):
        raise TypeError("df 必须是字典，键为表名，值为对应的 DataFrame。")

    for table_name, cols in required_columns.items():
        if table_name not in df:
            raise KeyError(f"缺少输入表：{table_name}")
        missing_cols = [col for col in cols if col not in df[table_name].columns]
        if missing_cols:
            raise KeyError(f"表 {table_name} 缺少字段：{missing_cols}")

    out_cols = ["date", "instrument", "factor"]

    def empty_result():
        return pd.DataFrame(columns=out_cols)

    start_date = pd.Timestamp("2020-01-01")

    # 独立复制交易日历，避免修改传入数据
    cal = df["AShareCalendar"][["trade_days"]].copy()
    cal["trade_days"] = pd.to_datetime(cal["trade_days"], errors="coerce").dt.normalize()
    cal = cal.dropna(subset=["trade_days"]).drop_duplicates()
    cal = cal.sort_values("trade_days")
    cal = cal[cal["trade_days"] >= start_date]

    if cal.empty:
        return empty_result()

    trade_days = cal["trade_days"].reset_index(drop=True)
    max_trade_date = trade_days.max()

    # 独立复制一致目标价事件表，并做类型转换
    rat = df["AShareStockRatingConsus"][
        required_columns["AShareStockRatingConsus"]
    ].copy()

    rat["s_info_windcode"] = rat["s_info_windcode"].astype("string")
    rat["rating_dt"] = pd.to_datetime(rat["rating_dt"], errors="coerce")
    rat["opdate"] = pd.to_datetime(rat["opdate"], errors="coerce").dt.normalize()
    rat["s_est_price"] = pd.to_numeric(
        rat["s_est_price"], errors="coerce"
    ).astype("float64")
    rat["s_est_priceinstnum"] = pd.to_numeric(
        rat["s_est_priceinstnum"], errors="coerce"
    ).astype("float64")

    # 2020-01-01 前记录不读取；超过最后交易日的事件不参与观察区间内对齐
    rat = rat.dropna(subset=["s_info_windcode", "opdate"])
    rat = rat[
        (rat["opdate"] >= start_date)
        & (rat["opdate"] <= max_trade_date)
    ]

    if rat.empty:
        return empty_result()

    # 同一股票同一可得日期只保留一个最新版本。
    # 先按证券、可得日期、评级日期排序，rating_dt 越新越优先。
    rat = rat.sort_values(
        ["s_info_windcode", "opdate", "rating_dt"],
        na_position="first",
    )
    rat = rat.drop_duplicates(
        subset=["s_info_windcode", "opdate"],
        keep="last",
    )

    instruments = rat["s_info_windcode"].dropna().unique()
    if len(instruments) == 0:
        return empty_result()

    # 构建日频证券-交易日观察面板
    trade_days_index = pd.Index(trade_days, name="date")
    instruments_index = pd.Index(instruments, name="instrument")

    panel = pd.MultiIndex.from_product(
        [trade_days_index, instruments_index],
        names=["date", "instrument"],
    ).to_frame(index=False)

    # 统一 panel 与 events 的 instrument dtype，避免 merge_asof 因 dtype 不一致匹配为空
    panel["instrument"] = panel["instrument"].astype(object)
    panel = panel.sort_values(["date", "instrument"]).reset_index(drop=True)

    # 事件表按可得日期与证券排序，用于 merge_asof 向后对齐
    events = rat[
        [
            "s_info_windcode",
            "opdate",
            "s_est_price",
            "s_est_priceinstnum",
        ]
    ].rename(
        columns={
            "s_info_windcode": "instrument",
            "opdate": "avail_date",
        }
    )

    events["instrument"] = events["instrument"].astype(object)
    events = events.sort_values(["avail_date", "instrument"]).reset_index(drop=True)

    merged = pd.merge_asof(
        panel,
        events,
        left_on="date",
        right_on="avail_date",
        by="instrument",
        direction="backward",
    )

    # 最新一致预测版本中，覆盖机构数等于 0 或目标价缺失时，当日一致目标价缺失。
    # 覆盖机构数为空值按未知处理，不因空值删除有效目标价。
    price = pd.to_numeric(merged["s_est_price"], errors="coerce").astype("float64")
    inst_num = pd.to_numeric(
        merged["s_est_priceinstnum"], errors="coerce"
    ).astype("float64")

    consensus_target_price = price.where(price.notna() & (inst_num != 0))
    consensus_target_price = consensus_target_price.where(
        pd.notna(consensus_target_price)
        & (consensus_target_price != float("inf"))
        & (consensus_target_price != float("-inf"))
    )

    merged["consensus_target_price"] = consensus_target_price

    # 按证券分组、按交易日排序后取 20 个交易日前值
    merged = merged.sort_values(["instrument", "date"]).reset_index(drop=True)

    prev_target_price = merged.groupby(
        "instrument", sort=False
    )["consensus_target_price"].shift(20)

    # 前值为非有限值、0 或负值视为缺失
    prev_target_price = prev_target_price.where(
        pd.notna(prev_target_price)
        & (prev_target_price != float("inf"))
        & (prev_target_price != float("-inf"))
    )
    prev_target_price = prev_target_price.where(prev_target_price > 0)

    factor = (
        merged["consensus_target_price"] / prev_target_price - 1.0
    )

    valid = (
        merged["consensus_target_price"].notna()
        & prev_target_price.notna()
        & (prev_target_price.abs() > 0)
    )

    factor = factor.where(valid)
    factor = factor.where(
        pd.notna(factor)
        & (factor != float("inf"))
        & (factor != float("-inf"))
    )

    result = pd.DataFrame(
        {
            "date": merged["date"],
            "instrument": merged["instrument"],
            "factor": factor,
        }
    )

    # 覆盖机构数为 0 或目标价缺失时该股当日不计算，不应出现在最终输出中。
    # 仅保留当日一致目标价非缺失的股票-日期记录；窗口不足导致因子缺失的记录仍保留。
    result = result.loc[merged["consensus_target_price"].notna()].copy()

    result = result[result["date"] >= start_date].copy()
    result = result.drop_duplicates(subset=["date", "instrument"], keep="last")
    result = result.sort_values(["date", "instrument"]).reset_index(drop=True)

    return result[out_cols]
