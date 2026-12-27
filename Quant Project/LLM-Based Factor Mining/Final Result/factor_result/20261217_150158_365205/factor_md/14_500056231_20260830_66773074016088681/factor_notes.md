# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056231_20260830_66773074016088681.md
状态：failed

未完成阶段：quantify；ValueError: 重构缺少具体调整依据 adjustment
跳过因子：PetPackagingCostExposure；WindFieldsUnmapped: Plan 1 failed because Wind does not provide a daily PET bottle-chip price series and AShareSalesSegment lacks an announcement/availability date plus a PET-bottled beverage product identifier. Plan 2 considered alternative physical implementations: using A-share oil/petrochemical equity returns as a daily oil-shock proxy, and using beverage product revenue share or return beta to oil as an individual exposure proxy. However, without a dated PET-specific packaging exposure field, the cross-sectional necessary condition (each firm's PET packaging cost exposure) cannot be observed; substituting broad beverage revenue share or equity beta would change the original mechanism and introduce unverified mapping assumptions. Using only daily equity returns would also fail to identify PET packaging cost exposure separately from oil revenue, market beta, and other business exposures. Therefore no reasonable alternative preserves the core mechanism with available data, and the candidate is rejected rather than forced into an unsupported proxy.
跳过因子：RainSensitiveDemandExposure；WindFieldsUnmapped: 机制清晰（异常多雨抑制现饮场景→啤酒销量/营收承压，天气正常化后弹性恢复，见 report_s15/report_s101/report_s130），但要形成日频截面因子必须同时具备两个可观测要素：(1) 真实日频天气冲击；(2) 各股自身的现饮/区域收入敞口。前一方案已证明二者在本次 Wind 能力范围内均不可得：wind_capabilities 全部为股票、财务、公告、交易类表，没有任何日频降水/气温或降水距平字段，也没有可替代的气象 EDB 表，因此无法构造 plan 1 的 NATIONAL_PRECIPITATION_ANOMALY_PCT 或 plan 2 的 REGIONAL_PRECIPITATION_ANOMALY_PCT；如改用外部气象数据则不属于可映射字段，构成未定义的上游依赖，仍会重现 Plan 1/2 的 WindFieldsUnmapped。曝光端同样不可行：AShareSalesSegment 仅有 s_segment_item/s_segment_itemcode/report_period/s_segment_sales 一类字段，缺少标准地区代码与公告/实际可得日期，无法按观察日取最新区域收入权重，也无现饮/餐饮渠道标识；AShareIncome 只能提供总营收作分母，不能产生个股区域或渠道结构差异。若改用个股日行情或资金流对天气的敏感度作为替代，则属于用价格结果反推天气冲击，既循环又改变了原文的天气→终端动销机制，不能作为合法替代路径。因此该候选虽在基本面上有依据，但缺少可由日频观测实际驱动的可计算口径，按规则拒绝，不以行业均值、案例公司数值或共同市场变量填充。；机制与 candidate_0001 同源（多雨或异常天气抑制饮料终端动销，使营收增速放缓，天气改善后动销与补库恢复，见 report_s295/report_s301，与 report_s117 的降水距平证据同向），按机制/对象去重后与啤酒候选共用同一套可观测要素，即日频天气冲击×个股天气敏感敞口。同样受制于：wind_capabilities 中不存在任何日频降水/气温原始字段，外部气象序列无法映射为本任务的可用输入；AShareSalesSegment 无标准地区维度、无公告日期，不能按观察日对齐个股区域收入权重，也无户外/现饮渠道或天气敏感单品收入占比字段；原文中出现的东鹏饮料等仅为案例，不能作为固定选股或取值来源。候选给出的‘天气敏感单品收入占比’代理在 Wind 中无对应可核验字段，若以其他财务比率替代则与天气敏感度无经济联系，属于机械乘子，违反个股敞口必须可观测的要求。由于日频天气观测不可得，该逻辑只能退化为低频（季度/月度）事件判断，无法满足日频输出且每日新观测可改变信号值的要求，故拒绝，不通过更换窗口、改用全国共同值或引入价格类代理凑出日频变化。
跳过因子：SustainableDividendYield；ReviewBlocked: AShareCashFlow 存在多个 statement_type 时，代码按 report_period 和 statement_type 字典序任意选取，可能混用合并/母公司口径或缺失口径；需补充 Wind 报表口径映射并固定同一口径构造 FCF TTM，不能字典序择优。
本次没有成功提取到此研报的因子。

