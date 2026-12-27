# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056205_20260829_7650847850493116616.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "AShareIncome 的 statement_type 未参与筛选和去重，同一报告期/公告日可能混入合并报表、母公司报表等多口径归母净利润，导致 TTM 和同比增速错误；应按定义固定合并报表口径后再拆单季、滚动求和。；日频面板由全部证券×全部交易日构造，ROE_TTM 和归母净利润同比增速的截面排名包含了当日无有效 PB 的股票，未按当日有效 PB 确定计算对象，会改变有效 PB 股票的分位和因子值；应先按当日有效 PB 及所需财务数据确定样本，再在有效样本内做截面排名。", "evaluation": {"static_warnings": ["L179 PERF401 Use `list.extend` to create a transformed list", "L249 PERF401 Use `list.extend` to create a transformed list"], "attempts": 3, "review": {"errors": ["AShareIncome 的 statement_type 未参与筛选和去重，同一报告期/公告日可能混入合并报表、母公司报表等多口径归母净利润，导致 TTM 和同比增速错误；应按定义固定合并报表口径后再拆单季、滚动求和。", "日频面板由全部证券×全部交易日构造，ROE_TTM 和归母净利润同比增速的截面排名包含了当日无有效 PB 的股票，未按当日有效 PB 确定计算对象，会改变有效 PB 股票的分位和因子值；应先按当日有效 PB 及所需财务数据确定样本，再在有效样本内做截面排名。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

