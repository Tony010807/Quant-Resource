# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：16_4545822004_001_1301567668268372520.md
状态：empty

跳过因子：ContractOrderIntakeIntensity；ReviewBlocked: 当同一证券、同一报告期、同一可得日下存在多个 statement_type 且 s_fa_gr_ttm 数值不同时被整体置为 NaN，会丢弃绝大多数公司的合并报表 TTM 营业总收入并显著缩小股票池；应按合并报表口径的 statement_type 选值（枚举含义无依据则属映射缺口需补全），而非冲突即 NaN。
本次没有成功提取到此研报的因子。

