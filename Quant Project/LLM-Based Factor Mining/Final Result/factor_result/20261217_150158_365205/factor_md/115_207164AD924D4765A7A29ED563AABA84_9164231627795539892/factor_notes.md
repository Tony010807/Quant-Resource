# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：115_207164AD924D4765A7A29ED563AABA84_9164231627795539892.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "一致预期 EPS 的选取在未明确映射的情况下强制要求 rolling_type 和 benchmark_yr 非空，按 rolling_type 字典序任选一条，并优先选择 benchmark_yr 严格晚于 est_dt 年份的记录；这些额外条件可能误删有效记录或选错前瞻 EPS。应按因子定义以 est_dt 和 est_eps 确定最新可得值，或使用明确映射的 rolling_type/benchmark_yr 规则。；行业分类直接使用 wind_ind_code 作为 INDUSTRY_CODE，未按 level 2 过滤；若该表包含多级行业代码，会混用不同层级计算同行业中位数，导致分组错误。应使用明确映射的 level 2 字段或过滤条件。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["一致预期 EPS 的选取在未明确映射的情况下强制要求 rolling_type 和 benchmark_yr 非空，按 rolling_type 字典序任选一条，并优先选择 benchmark_yr 严格晚于 est_dt 年份的记录；这些额外条件可能误删有效记录或选错前瞻 EPS。应按因子定义以 est_dt 和 est_eps 确定最新可得值，或使用明确映射的 rolling_type/benchmark_yr 规则。", "行业分类直接使用 wind_ind_code 作为 INDUSTRY_CODE，未按 level 2 过滤；若该表包含多级行业代码，会混用不同层级计算同行业中位数，导致分组错误。应使用明确映射的 level 2 字段或过滤条件。"], "warnings": [], "mapping": []}}}
跳过因子：OverseasRevenueFXExposure；WindFieldsUnmapped: Plan 1 的缺口无法在给定 Wind 能力内解决：没有任何外汇/汇率表提供 USD/CNY 或其他币种的日频收盘价、中间价或日收益率，因此无法构造每日汇率冲击这一原文机制所需的日频驱动项；AShareSalesSegment 仍缺少可稳定识别海外/境内地区的数值字段及对应公告可得时点，AShareIncome 只有总营收，无法按观察时点逐股重建“最新披露海外收入/总营收”；AShareFinancialExpense/AShareFinancialIndicator 即便能提供汇兑损益或财务费用，也只是报告期低频信息，不能替代每日汇率变动。若改用个股日收益、行业收益差或资金流作为汇率/贸易冲击代理，会把原机制改为收益动量、行业轮动或资金流机制，原文证据不支持。故该候选无法同时满足日频驱动、个股海外敞口差异和同日截面可排序要求，如实拒绝。
本次没有成功提取到此研报的因子。

