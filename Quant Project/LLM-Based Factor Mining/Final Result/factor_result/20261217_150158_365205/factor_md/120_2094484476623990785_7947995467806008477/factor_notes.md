# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：120_2094484476623990785_7947995467806008477.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "static", "error": "第 166 行 merge_asof 右表需要按 'first_ann_date' 全局升序。请在参数中显式使用 .sort_values('first_ann_date', kind='stable')，证券、报告期等分组列不能排在时间键之前。"}
跳过因子：PowerFuelPriceSpreadSensitivity；ReviewBlocked: 电力/煤炭行业集合的识别仅对 `wind_ind_code` 做中文正则匹配（电力生产|火电|火力发电 等）。AShareIndustriesClass 的 `wind_ind_code` 通常是行业代码而非名称，文本匹配将全部落空，导致电力、煤炭基准均为空、整个因子缺失；即使含名称，真实行业名（如“电力、热力生产和供应业”）也未必被现有正则覆盖。需提供可依据的行业名称/代码映射来识别电力与煤炭行业，否则无法实现基准。
本次没有成功提取到此研报的因子。

