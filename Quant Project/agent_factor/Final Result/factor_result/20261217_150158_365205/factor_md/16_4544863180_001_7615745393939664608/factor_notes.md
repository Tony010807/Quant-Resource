# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：16_4544863180_001_7615745393939664608.md
状态：empty

跳过因子：PresaleFundingStressAmplification；ReviewBlocked: 代码依赖 sw_ind_name、sw_ind_level、cur_sign_is_current、statement_type_name 等映射列，但原始输入表仅提供 cur_sign 和 statement_type，未提供这些映射；运行会直接报 MAPPING 而无法计算因子。应使用已有字段或明确提供映射，不得猜测编码含义。
本次没有成功提取到此研报的因子。

