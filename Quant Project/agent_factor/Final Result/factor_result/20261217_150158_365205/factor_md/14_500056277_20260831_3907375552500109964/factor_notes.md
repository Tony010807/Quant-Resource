# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056277_20260831_3907375552500109964.md
状态：empty

跳过因子：PostEarningsConsensusRevision；ReviewBlocked: 缺少 statement_type 到合并报表的映射，代码按 statement_type 排序取最后会随机选到母公司或调整报表，导致归母净利润实际值口径错误；应明确使用合并报表口径或报告无法实现。；缺少 consen_data_cycle_typ/s_est_yeartype 到一致预测口径的映射，代码按枚举排序取最后会在不同快照日混用不同汇总口径，导致 surprise 和 revision 不可比；应明确固定口径或报告无法实现。
本次没有成功提取到此研报的因子。

