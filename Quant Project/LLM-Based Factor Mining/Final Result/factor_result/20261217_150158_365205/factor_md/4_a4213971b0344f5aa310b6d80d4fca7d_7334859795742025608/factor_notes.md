# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：4_a4213971b0344f5aa310b6d80d4fca7d_7334859795742025608.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "敞口取数未按“合并报表（累计）”口径筛选 statement_type，而是把它当作字符串排序列、用 keep=\"last\" 取字典序最大者作版本 tiebreak；AShareIncome 同一 (instrument, report_period, avail_date) 通常同时存在合并/母公司、累计/单季度多行，字典序最大往往命中母公司或单季度版本，导致 oper_rev 与资本市场业务收入的统计口径错误、EXPOSURE 失真。应显式按合并累计口径选定利润表科目（statement_type 需按其业务含义解析并固定为合并累计），再计算敞口，而不是依赖字典序选择。；资本市场业务收入用四个科目 min_count=1 求和，使仅提供 plus_net_invest_inc（投资收益）的非资本市场类公司（银行、地产及一般工商企业）也得到非零敞口，与“银行地产等敞口为 0 或缺失、信号接近 0”“只覆盖具资本市场业务敞口股票”的实体口径及保留约束不符，横截面会被泛投资收益污染。应按具资本市场业务收入（券商/保险/资管业务科目）定义敞口，仅对具备资本市场业务收入敞口的股票给出 EXPOSURE，其余保持缺失，不把普通投资收益当作资本市场业务收入。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["敞口取数未按“合并报表（累计）”口径筛选 statement_type，而是把它当作字符串排序列、用 keep=\"last\" 取字典序最大者作版本 tiebreak；AShareIncome 同一 (instrument, report_period, avail_date) 通常同时存在合并/母公司、累计/单季度多行，字典序最大往往命中母公司或单季度版本，导致 oper_rev 与资本市场业务收入的统计口径错误、EXPOSURE 失真。应显式按合并累计口径选定利润表科目（statement_type 需按其业务含义解析并固定为合并累计），再计算敞口，而不是依赖字典序选择。", "资本市场业务收入用四个科目 min_count=1 求和，使仅提供 plus_net_invest_inc（投资收益）的非资本市场类公司（银行、地产及一般工商企业）也得到非零敞口，与“银行地产等敞口为 0 或缺失、信号接近 0”“只覆盖具资本市场业务敞口股票”的实体口径及保留约束不符，横截面会被泛投资收益污染。应按具资本市场业务收入（券商/保险/资管业务科目）定义敞口，仅对具备资本市场业务收入敞口的股票给出 EXPOSURE，其余保持缺失，不把普通投资收益当作资本市场业务收入。"], "warnings": [], "mapping": []}}}
跳过因子：HealthcareInnovationEventExposure；ReviewBlocked: AShareIncome 的 statement_type 未参与筛选，同一报告期存在多口径营业收入时敞口会被置为缺失；需按定义提供并使用合并报表口径映射，否则无法稳定计算营业收入分母。
本次没有成功提取到此研报的因子。

