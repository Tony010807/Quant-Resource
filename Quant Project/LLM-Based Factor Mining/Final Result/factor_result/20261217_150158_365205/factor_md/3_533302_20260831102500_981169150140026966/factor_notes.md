# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：3_533302_20260831102500_981169150140026966.md
状态：empty

跳过因子：RelativePBDiscountRepair；ReviewBlocked: AShareTTMAndMRQ 的 statement_type 枚举含义未提供，代码却先跨所有 statement_type 取最新报告期、再按字符串排序保留最后一条并据此匹配上年同期，属于猜测编码，可能选错或漏掉同口径 ROE。应先按明确的报表类型映射（如合并报表）过滤 statement_type，再取最新报告期及上年同期；若映射不可得应报 [MAPPING]。
本次没有成功提取到此研报的因子。

