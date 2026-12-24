# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：25_17944055870001152_3347152339177897476.md
状态：empty

跳过因子：BrokerActivityRevenueExposure；ReviewBlocked: AShareIncome 的 statement_type 未建立合并/母公司口径映射，代码在多个 statement_type 的 oper_rev 不同时直接将 TOTAL_OPERATING_REVENUE 置缺失，会使大多数券商长期无法计算；需明确并使用合并报表口径（或提供 statement_type 映射），不能在多口径并存时丢弃。
跳过因子：BrokerMergerEventIntensity；ReviewBlocked: 结束状态完全依赖自拟的 progress 枚举集合，未提供或核对 Wind 正式 progress 码表，属于猜测枚举；可能误判完成/终止/取消或漏判，直接改变活跃窗口和金额。应使用有依据的 progress 映射，无法确认状态的事件不计算。
本次没有成功提取到此研报的因子。

