# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：7_999112702_3465124943915250771.md
状态：empty

跳过因子：BrokerMarketActivityExposure；ReviewBlocked: AShareIncome/AShareBalanceSheet 未使用 statement_type 区分合并报表与母公司报表，同一公告日多报表类型会被 single_value 判为缺失并整条丢弃；需按 Wind statement_type 的明确映射选择合并报表口径，否则财务数据会大量缺失。
本次没有成功提取到此研报的因子。

