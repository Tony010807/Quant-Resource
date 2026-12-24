# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399037_1788216256000_5013370420201880650.md
状态：empty

跳过因子：OneOffTaxAdjustedEarningsSurprise；ReviewBlocked: AShareIncome 的 `statement_type` 未筛选，可能混入非合并报表口径，导致净利润、所得税费用、利润总额不一致；需按合并报表口径筛选或补充明确映射。；AShareConsensusData 的 `s_est_yeartype` 和 `consen_data_cycle_typ` 未筛选，可能混入不同预测类型/周期的记录，导致一致预期净利润取值错误；需按对应预测年度和均值口径筛选或补充明确映射。
本次没有成功提取到此研报的因子。

