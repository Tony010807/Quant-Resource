# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：124_15820698_7337753744820015234.md
状态：failed

未完成阶段：wind_mapping；ValueError: Oracle SQL 预检失败：ORA-00904: "W"."S_INFO_COMPCOD": invalid identifier
跳过因子：PTAProcessingSpreadExposure；WindFieldsUnmapped: 无法在保留原经济机制的前提下构造合规日频截面因子。原文核心变量是PTA加工费，即PTA价格与PX成本之差，并需PX供给约束与石脑油成本端让利共同验证；其个股差异来自PTA收入/产能敞口与PX自给率。当前Wind能力目录未提供日频PTA、PX、石脑油现货或期货价格字段，也未提供个股PX自给率字段，且不能用固定公司名单、行业成分或A股价格走势替代商品加工费，否则会改变原投资机制。此前方案已因上述字段不可映射失败，本轮无合理替代物理实现，故拒绝而非强凑代理。
跳过因子：PolyesterFilamentSpreadExposure；ReviewBlocked: 将 s_segment_item 归类为长丝/PTA/MEG 依赖关键词子串（长丝|POY|FDY|DTY、PTA、MEG|乙二醇），缺少经确认的分部项目名映射；一旦 Wind 分部名称使用其他写法（如 PTA 记作“精对苯二甲酸”），会漏配导致长丝组/原料组构成变化，进而使共同的 PEER_SPREAD 系统性偏移并污染全部个股因子值。应使用经核验的分部项目名映射，并明确按汇总层级取数，避免汇总项与明细子项同时命中造成重复计数。
本次没有成功提取到此研报的因子。

