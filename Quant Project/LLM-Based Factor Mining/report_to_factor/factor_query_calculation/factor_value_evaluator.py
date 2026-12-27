"""正式计算的输出约束和质量告警。"""

import pandas as pd

from report_to_factor.factor_extraction.generate_code.sql.sql_validator import WIND_START_DATE


def wind_dates(values):
    """将 Wind 日期字段统一转换为不含时分秒的日期序列，无法解析的值记为缺失。"""
    if pd.api.types.is_datetime64_any_dtype(values):
        return values.dt.normalize()
    text = values.astype("string").str.strip().str.replace(r"^(\d{8})\.0+$", r"\1", regex=True)
    return pd.to_datetime(text, format="ISO8601", errors="coerce").dt.normalize()


def check_factor_quality(result, cutoff, *, log=print):
    """检查因子缺失、同值集中、长期不变及极端值，返回质量统计和告警。"""
    warnings = []

    def warn(message):
        """将质量告警加入返回列表并立即写入日志。"""
        warnings.append(message)
        log(message, flush=True)

    valid = result.dropna(subset=["factor"])
    if valid.empty:
        raise ValueError("缺输入：观察范围内没有非空因子值。")
    value = valid["factor"]
    missing = 1 - len(valid) / len(result)
    counts = value.value_counts()
    modal_share = counts.iat[0] / len(valid)
    log(
        f"因子质量：空值率 {missing:.2%}；不同值 {len(counts)}；"
        f"最高同值 {counts.index[0]:.6g}（{modal_share:.2%}）。",
        flush=True,
    )
    if missing >= 0.5 or modal_share >= 0.5:
        warn("质量告警：空值率或最高同值占比至少为 50%。")
    daily = valid.groupby("date")["factor"].agg(["size", "min", "max"])
    multi = daily[daily["size"].gt(1)]
    if not multi.empty and multi["min"].eq(multi["max"]).all():
        warn(f"质量告警：{len(multi)} 个多证券交易日均为截面同值，请核对因子定义和分组。")
    if daily["min"].eq(daily["max"]).all():
        changes = daily["min"].ne(daily["min"].shift())
        last_change = daily.index[changes][-1]
        if (cutoff - last_change).days >= 180:
            warn(f"质量告警：序列自 {last_change.date()} 起未更新取值。")
    q01, median, q99 = value.quantile([.01, .5, .99])
    distance = (value - median).abs()
    if distance.gt(20 * max(q99 - q01, abs(median))).any():
        row = valid.iloc[distance.to_numpy().argmax()]
        warn(f"质量告警：疑似极端值 {row['instrument']} {row['date']:%Y-%m-%d} = {row['factor']:.6g}，请复核原始输入。")


    return {"rows": len(result), "valid": len(valid), "missing_ratio": float(missing),
            "unique_values": len(counts), "modal_share": float(modal_share), "warnings": warnings}


def validate_raw_factor_output(result, trading_days):
    """校验因子输出列、交易日连续性、日期与证券组合唯一性和数值，返回规范化的三列结果。"""
    keys = ["date", "instrument"]
    if result.columns.has_duplicates or set(result.columns) != {*keys, "factor"}:
        raise ValueError("因子函数必须返回 date、instrument、factor 三列。")
    if result[keys].isna().any().any():
        raise ValueError("因子结果的观察日期和证券必须非空，且组合唯一。")
    dates = wind_dates(result["date"])
    symbols = result["instrument"].astype("string").str.strip().str.upper()
    if dates.isna().any() or symbols.eq("").any():
        raise ValueError("因子结果包含无效日期或空证券代码。")
    calendar = pd.DatetimeIndex(wind_dates(trading_days)).dropna().unique()
    if dates.empty or (dates < WIND_START_DATE).any() or not dates.isin(calendar).all():
        raise ValueError(f"因子结果必须使用 {WIND_START_DATE} 起的 A 股交易日，且至少有一个观察日。")
    observed = pd.DatetimeIndex(dates.unique())
    expected = calendar[(calendar >= observed.min()) & (calendar <= observed.max())]
    if not expected.difference(observed).empty:
        raise ValueError("因子结果在首末观察日之间缺少交易日，请按日频计算并保留缺失因子值。")
    if pd.DataFrame({"date": dates, "instrument": symbols}).duplicated(keys).any():
        raise ValueError("因子结果的观察日期和证券必须非空，且组合唯一。")
    values = pd.to_numeric(result["factor"], errors="raise")
    if values.isin([float("inf"), float("-inf")]).any():
        raise ValueError("因子结果包含无穷值，请检查零分母及非有限值处理。")
    return result[[*keys, "factor"]].assign(date=dates, instrument=symbols, factor=values)
