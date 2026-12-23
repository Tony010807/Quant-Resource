# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399690_1788213987000_4106270997394609068.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "一致预期筛选未使用 `consen_data_cycle_typ` 和 `s_est_yeartype` 来识别正确的年度/下一财年预测，且对同一证券、同一报告期、同一估计日的多条记录按 `net_profit_avg`、`main_bus_inc_avg` 数值大小任意保留，可能选错一致预期口径；应按字段定义筛选正确类型/年度，若缺少必要映射则报 [MAPPING]。；用全量 `est_report_dt` 的众数推断财年末日时读取了观察日之后的一致预期记录，存在未来数据/历史修订泄漏；应按每个观察日可得信息确定财年，或直接使用已映射的预测年度字段，避免用未来记录影响历史日期。", "evaluation": {"static_warnings": ["L250 F841 Local variable `current_fy_end` is assigned to but never used"], "attempts": 3, "review": {"errors": ["一致预期筛选未使用 `consen_data_cycle_typ` 和 `s_est_yeartype` 来识别正确的年度/下一财年预测，且对同一证券、同一报告期、同一估计日的多条记录按 `net_profit_avg`、`main_bus_inc_avg` 数值大小任意保留，可能选错一致预期口径；应按字段定义筛选正确类型/年度，若缺少必要映射则报 [MAPPING]。", "用全量 `est_report_dt` 的众数推断财年末日时读取了观察日之后的一致预期记录，存在未来数据/历史修订泄漏；应按每个观察日可得信息确定财年，或直接使用已映射的预测年度字段，避免用未来记录影响历史日期。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

