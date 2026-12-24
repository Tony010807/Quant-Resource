# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：24_2094470296244203522_5056118905504494270.md
状态：empty

跳过因子：GrowthQualityWithConsensusRevision；ReviewBlocked: 一致预期未使用提供的 consen_data_cycle_typ 与 s_est_yeartype 做筛选，仅按 est_report_dt==财年末匹配、并在 (instrument, est_report_dt, avail_date) 上保留任意一条；当同一观察日存在多种口径的一致预期记录时会取到错误值，需要明确 FY1 均值记录所需枚举/周期的业务筛选依据。
本次没有成功提取到此研报的因子。

