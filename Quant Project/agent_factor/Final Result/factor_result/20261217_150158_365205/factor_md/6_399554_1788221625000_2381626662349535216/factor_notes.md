# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399554_1788221625000_2381626662349535216.md
状态：empty

跳过因子：OLEDPanelUtilizationExposure；ReviewBlocked: 下游面板行业识别函数被固定为返回空集合，导致 DOWNSTREAM_PANEL_RETURN_5D 恒为缺失、整个因子全为 NaN，日频驱动字段实际上从未参与计算，因子退化为不可用。需依据 Wind 行业分类（行业名称/说明或定义明确的行业代码映射）识别下游 OLED 面板厂商并正常计算等权 5 日累计收益；若确实缺少行业代码到行业名称的必要映射，应作为字段缺口明确上报，而不能直接产出全缺失的因子结果。
跳过因子：RawMaterialCostExposure；ReviewBlocked: AShareIndustriesClass 仅有 wind_ind_code，缺少上游原材料/化工行业代码映射，当前直接报错且未产出因子；需补充/确认有效行业映射后，按 entry_dt/remove_dt 逐日确定成员，计算等权日收益的5日累计，并代入最终公式。；未明确并应用 statement_type 的报表口径筛选，可能在同一报告期混入不同报表类型；需提供 statement_type 映射并统一营业成本与营业收入口径。；未映射 s_dq_tradestatus 的停牌状态，无法按口径排除停牌日或置为缺失；需提供交易状态映射并据此处理日收益。
本次没有成功提取到此研报的因子。

