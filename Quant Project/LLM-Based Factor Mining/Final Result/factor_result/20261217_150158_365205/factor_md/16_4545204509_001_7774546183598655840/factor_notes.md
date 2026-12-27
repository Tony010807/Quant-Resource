# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：16_4545204509_001_7774546183598655840.md
状态：failed

未完成阶段：quantify；ValueError: 重构缺少具体调整依据 adjustment
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "AShareIncome 的合并报表口径筛选依赖于 statement_type 文本包含“合并/consolidated”，但 Wind 该字段实际是数值代码，文本匹配会全部失败；随后又按 (instrument, report_period, available_date) 内 total_gross.nunique 做去重，当同一报告期同一公告日同时存在合并报表和母公司报表（绝大多数 A 股都是这种情况）时 nunique>1，total_gross 被整体置为缺失，进而导致 ratio 和因子几乎全为缺失。应使用可核实的 statement_type 业务映射正确选取合并报表口径（并区分累计/单季），或采用不会把有效值置空的合并方式，保证 total_gross 能被正确填充。；总毛利以 segment_avail 与 income 的 available_date 精确相等进行关联，但 segment_avail 在 AShareAnnInf 缺失时来自 AShareIssuingDatePredict 的预计披露日期，而 income 仅有实际公告日（ann_dt/actual_ann_dt），两者不会相等；这些股票会被关联为空，total_gross 与因子被置为缺失。应在同一报告期内按分部快照可得日对利润表版本做可得性对齐（保留分部数据口径所需的同一报告期约束），避免因预计披露日场景导致整段被丢弃。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["AShareIncome 的合并报表口径筛选依赖于 statement_type 文本包含“合并/consolidated”，但 Wind 该字段实际是数值代码，文本匹配会全部失败；随后又按 (instrument, report_period, available_date) 内 total_gross.nunique 做去重，当同一报告期同一公告日同时存在合并报表和母公司报表（绝大多数 A 股都是这种情况）时 nunique>1，total_gross 被整体置为缺失，进而导致 ratio 和因子几乎全为缺失。应使用可核实的 statement_type 业务映射正确选取合并报表口径（并区分累计/单季），或采用不会把有效值置空的合并方式，保证 total_gross 能被正确填充。", "总毛利以 segment_avail 与 income 的 available_date 精确相等进行关联，但 segment_avail 在 AShareAnnInf 缺失时来自 AShareIssuingDatePredict 的预计披露日期，而 income 仅有实际公告日（ann_dt/actual_ann_dt），两者不会相等；这些股票会被关联为空，total_gross 与因子被置为缺失。应在同一报告期内按分部快照可得日对利润表版本做可得性对齐（保留分部数据口径所需的同一报告期约束），避免因预计披露日场景导致整段被丢弃。"], "warnings": [], "mapping": []}}}
跳过因子：FXNetMonetaryExposure；WindFieldsUnmapped: 方案1已因Wind无美元兑人民币日频汇率字段、AShareBalanceSheet无外币货币性资产/外币货币性负债币种拆分而失败。重新审视可用目录后仍无合理的物理实现路径：AShareFinancialExpense、AShareIncome纵能提供汇兑损益或财务费用，也仅低频且无法得到逐日汇率冲击；AShareSalesSegment海外收入占比可作为敞口代理但缺日频汇率乘子；以股价收益、资金流或市场指数替代汇率会改变原文机制，且不能解释汇兑损失渠道。因此无法在不虚构数据、不更换机制的前提下构造日频截面因子。
跳过因子：FedHikeExpectationGoldRevenueExposure；WindFieldsUnmapped: 无法在既有Wind能力内重构该因子。原机制需要可日频观测的美联储加息预期冲击（或实际利率、美元指数等替代）与可逐股计算的黄金收入敞口共同进入公式。Wind表中没有联邦基金利率期货隐含加息概率、OIS、美债实际收益率、美元指数或黄金价格等日频宏观/商品字段；AShareSalesSegment等财务分部数据也不足以可靠识别“自产金/黄金业务收入”并按公告日切换，且该数据为低频。若仅用低频黄金收入占比，缺少每日真实观测改变信号；若用A股行情、资金流或行业/概念成员关系替代，则无法识别美联储加息预期对金价再对个股黄金盈利敞口的传导，且会把行业/概念成分当作筛选条件或引入与机制无关的共同冲击。故无法构造满足同一经济机制、日频更新和截面差异要求的可计算定义。
本次没有成功提取到此研报的因子。

