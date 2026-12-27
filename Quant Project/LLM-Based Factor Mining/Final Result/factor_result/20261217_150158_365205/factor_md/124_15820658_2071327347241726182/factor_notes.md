# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：124_15820658_2071327347241726182.md
状态：empty

跳过因子：GrowthMarginExpectationRevision；ReviewBlocked: 代码对 statement_type、consen_data_cycle_typ、s_est_yeartype 的取值映射（如 408001000/合并报表、1/年度、当年/次年）属于未提供依据的猜测，可能错误剔除有效记录。应使用明确的 Wind 字段映射，或在不影响口径的前提下移除冗余过滤（如年度预测可由 est_report_dt 为 12-31 判定，fiscal_year 可由 est_report_dt 判定，无需 yeartype 校验）。
本次没有成功提取到此研报的因子。

