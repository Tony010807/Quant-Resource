# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：7_999112544_1546583059188316772.md
状态：empty

跳过因子：GoldJewelryVolatilityExposure；ReviewBlocked: 缺少 wind_ind_code 到黄金矿业行业的明确映射，代码将 gold_ind_codes 设为 None，导致 GOLD_IND_RET 和最终因子全部为 NaN，未实现因子；应补充明确映射或按 [MAPPING] 报告，不能以全缺失作为实现。；AShareIncome 的 statement_type 未做合并/母公司口径映射，代码在多个 oper_rev 不一致时直接置缺失，会导致大量股票 TOTAL_REV 缺失；应补充 statement_type 到合并营业收入口径的明确映射并选择合并报表，若无法确定则按 [MAPPING] 报告。
本次没有成功提取到此研报的因子。

