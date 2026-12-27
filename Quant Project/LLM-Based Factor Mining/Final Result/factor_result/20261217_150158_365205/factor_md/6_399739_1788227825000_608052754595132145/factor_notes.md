# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399739_1788227825000_608052754595132145.md
状态：empty

跳过因子：StorageMarginMaterialCostPressure；ReviewBlocked: 实现将 UPSTREAM_MATERIAL_MEAN_RETURN 硬编码为 NaN，导致日频驱动完全未参与、因子全为缺失；需按观察日有效行业分类筛选上游电池材料行业股票，计算 DAILY_RETURN 的等权均值并要求至少5只有效股票。若 wind_ind_code 到行业名称的映射确实缺失，应报 [MAPPING] 并补充该映射，而不是直接返回全缺失。
本次没有成功提取到此研报的因子。

