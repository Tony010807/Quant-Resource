# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：6_399770_1788230339000_7337077270914410295.md
状态：empty

跳过因子：IncomeValuationComposite；ReviewBlocked: 股本表忽略了 is_valid 列，可能把无效股本记录纳入计算；同一 change_dt/ann_dt 出现多个 tot_shr 时直接置缺失也可能误删有效记录。需要 is_valid 的有效记录映射/过滤条件来选取正确总股本；若缺少该业务映射，应报 [MAPPING]。
本次没有成功提取到此研报的因子。

