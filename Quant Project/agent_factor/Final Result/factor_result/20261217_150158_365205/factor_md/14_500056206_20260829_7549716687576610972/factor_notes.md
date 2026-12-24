# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056206_20260829_7549716687576610972.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "输出被硬编码限制在 2020-01-01 之后（output_start 及用 output_dates 过滤 eod），因子定义并未规定起始日期，会丢弃更早交易日的有效结果，与按全部有效交易日计算的实现不一致；应按数据实际可用的 A 股交易日输出，不人为设定起始日期下限。；计算 FVTPL/归母权益敞口时，虽然 required_columns 里保留了 crncy_code，但全程未用它做任何过滤；定义要求 FVTPL_ASSETS 与 TOTAL_PARENT_EQUITY 均为人民币元口径，报表表可能含非人民币币种记录，未按人民币币种筛选会混用不同单位导致敞口比例错误；应依据数据约定的币种编码仅保留人民币口径的合并报表记录。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["输出被硬编码限制在 2020-01-01 之后（output_start 及用 output_dates 过滤 eod），因子定义并未规定起始日期，会丢弃更早交易日的有效结果，与按全部有效交易日计算的实现不一致；应按数据实际可用的 A 股交易日输出，不人为设定起始日期下限。", "计算 FVTPL/归母权益敞口时，虽然 required_columns 里保留了 crncy_code，但全程未用它做任何过滤；定义要求 FVTPL_ASSETS 与 TOTAL_PARENT_EQUITY 均为人民币元口径，报表表可能含非人民币币种记录，未按人民币币种筛选会混用不同单位导致敞口比例错误；应依据数据约定的币种编码仅保留人民币口径的合并报表记录。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

