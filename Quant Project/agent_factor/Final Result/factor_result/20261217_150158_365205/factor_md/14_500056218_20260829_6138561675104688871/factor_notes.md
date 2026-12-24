# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056218_20260829_6138561675104688871.md
状态：failed

未完成阶段：wind_mapping；ValueError: AShareRightIssue 未收录字段：crncy_code
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "使用交易日历与全部证券做笛卡尔积构造面板，导致未上市、无行情或财务数据缺失的日期也生成记录，且最终未剔除因子为 NaN 的行；这违反了“按每日有效数据确定计算对象”和“缺失或非正值视为无效并从当日计算中剔除”的口径。应基于实际行情记录构造日频面板，并在输出前仅保留 MARKET_CAP、TOTAL_LIABILITIES、INVESTMENT_PROPERTY 均有效且分母为正的观测，避免用全量交叉连接制造无效行。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["使用交易日历与全部证券做笛卡尔积构造面板，导致未上市、无行情或财务数据缺失的日期也生成记录，且最终未剔除因子为 NaN 的行；这违反了“按每日有效数据确定计算对象”和“缺失或非正值视为无效并从当日计算中剔除”的口径。应基于实际行情记录构造日频面板，并在输出前仅保留 MARKET_CAP、TOTAL_LIABILITIES、INVESTMENT_PROPERTY 均有效且分母为正的观测，避免用全量交叉连接制造无效行。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

