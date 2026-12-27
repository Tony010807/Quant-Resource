# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：7_999112592_8965650530827913911.md
状态：empty

跳过因子：BrokerageCreditRevenueExposureToMarketActivity；ReviewBlocked: 代码将 statement_type 硬编码为 "408001000" 视为合并报表口径，但输入未提供该枚举映射依据，属猜测编码含义；若该值不符会导致 AShareIncome 记录被整体过滤、因子全缺失，或误删应保留记录。需确认合并利润表的正确 statement_type 枚举后再用于筛选。
跳过因子：WealthManagementDistributionRevenueExposureToMarketActivity；ReviewBlocked: 代码将 AShareIncome 的 statement_type 硬编码为 '408001000' 作为合并报表用于筛选，属无依据猜测枚举含义；若实际编码不一致会误删全部营业收入记录使因子整体缺失。应核对并采用正确的合并报表 statement_type 取值（或基于数据稳健选取），不得凭猜测过滤。
本次没有成功提取到此研报的因子。

