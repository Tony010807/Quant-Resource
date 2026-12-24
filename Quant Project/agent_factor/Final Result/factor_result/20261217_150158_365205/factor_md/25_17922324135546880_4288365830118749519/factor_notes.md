# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：25_17922324135546880_4288365830118749519.md
状态：empty

跳过因子：FXFinancialExpenseExposure；ReviewBlocked: 当前实现未计算因子，直接将 factor 全部置为 NaN；缺少 USDCNY_CLOSE 的日频汇率原始表/字段映射，无法计算 60 交易日汇率变动。应补充汇率日频数据及字段映射，或明确报缺失，不能静默输出全缺失因子。；未从 AShareSalesSegment 与 AShareIncome 构造 OVERSEAS_REVENUE_SHARE；缺少境外/海外分部项目枚举口径及分部披露时点映射，无法按观察日已披露的最新报告期计算境外收入/营业收入。应提供可靠的分部项目到境外收入的映射，并按公告可得日对齐、oper_rev<=0 或未披露时保留缺失。
跳过因子：MaterialCostShockExposure；ReviewBlocked: 财务数据按 statement_type 分组但未筛选到唯一报表口径，同一证券同一报告期会同时保留合并/母公司等多套 TTM 序列，随后 `duplicated(["instrument","avail_date"])` 会把它们全部剔除，导致大量股票因子缺失。需明确并固定使用单一报表口径（如合并报表），该业务映射在输入中未给出。
本次没有成功提取到此研报的因子。

