# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056301_20260831_8601902722950329414.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "当前实现未将当日有效收盘价和前收盘价作为因子有效条件；对于 close/preclose 缺失或 preclose 为 0 的股票，虽然 ret 为缺失，但只要行业敞口、财务比率和商品同业篮子有效，仍会计算出非缺失 factor，违背实体要求。应在最终 factor 上仅保留 valid_ret 为真的股票日，或将无效收益行的 factor 置为缺失。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["当前实现未将当日有效收盘价和前收盘价作为因子有效条件；对于 close/preclose 缺失或 preclose 为 0 的股票，虽然 ret 为缺失，但只要行业敞口、财务比率和商品同业篮子有效，仍会计算出非缺失 factor，违背实体要求。应在最终 factor 上仅保留 valid_ret 为真的股票日，或将无效收益行的 factor 置为缺失。"], "warnings": [], "mapping": []}}}
跳过因子：WeatherDisruptionConstructionExposure；WindFieldsUnmapped: Previous plan required regional daily severe-weather indicators and regional construction revenue. A possible alternative exposure mapping is company registered province from AShareDescription plus construction revenue share from AShareSalesSegment/Income, but the available Wind capabilities provide no daily province-level extreme-weather, precipitation, or warning field. Without that daily observation, the weather-disruption shock cannot be observed and the signal would degenerate into a generic construction-sector beta if daily sector returns or volatility were used as substitutes. That would not preserve the original economic mechanism; therefore no implementable daily cross-sectional WeatherDisruptionConstructionExposure factor is available.
本次没有成功提取到此研报的因子。

