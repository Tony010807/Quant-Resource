# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：13_95270_4967263788319055256.md
状态：empty

跳过因子：RawMaterialCostExpenseOffset；WindFieldsUnmapped: candidate_0001 的核心日频机制要求用个股主要原材料日频价格变化乘以原材料成本占营业成本比例，再与销管研费用率同比改善比较。上一轮已因缺少 MAIN_RAW_MATERIAL_PRICE 和 RAW_MATERIAL_COST_SHARE 失败；本轮 Wind 能力清单仍无个股主要原材料现货或期货日频价格字段，也无原材料成本拆分字段。可用 AShareEODPrices 和行业分类构造的行业收益，或 AShareIncome/AShareFinancialIndicator 的总营业成本率，只能分别作为宽泛商品价格与总成本敞口的代理，不能识别公司主要原材料，且会把产品价格、需求、杠杆等非原材料因素混入，改变原文机制。AShareIncome/AShareFinancialIndicator 的毛利率和费用率仅为低频披露，单独使用只在公告日更新，不满足真实日频观测实际驱动信号的要求。没有不改变经济机制且可逐股统一计算的合理替代方案，故拒绝。
跳过因子：FXExposureProfitShock；ReviewBlocked: 海外分部收入识别使用 `s_segment_item` 文本包含“海外”的匹配，属于对业务枚举的猜测，且可能遗漏“境外/国外”等口径；应使用明确的 `s_segment_itemcode` 映射，若映射缺失应报 [MAPPING]。；营业收入未按 `statement_type` 选择合并报表口径，而是遇到多个不同值时置为缺失，导致大量股票无法计算；应使用明确的 `statement_type` 映射选择合并营业收入，若映射缺失应报 [MAPPING]。
本次没有成功提取到此研报的因子。

