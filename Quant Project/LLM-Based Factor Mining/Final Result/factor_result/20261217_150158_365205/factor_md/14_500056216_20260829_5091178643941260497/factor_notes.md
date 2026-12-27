# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056216_20260829_5091178643941260497.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "DPS_TTM 的 TTM 窗口实现错误：代码以最新报告期向前强制取四个季度，并要求四个季度均有有效分红记录，否则置为 NaN。A 股分红通常为年度或半年度，并非按季度披露，这会导致大量股票 DPS_TTM 被错误置为缺失，且与“最近十二个月已公告每股分红”的定义不符。应按公告可得时间汇总最近十二个月实际已公告的现金分红，而不是强制四个季度报告期均存在记录。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["DPS_TTM 的 TTM 窗口实现错误：代码以最新报告期向前强制取四个季度，并要求四个季度均有有效分红记录，否则置为 NaN。A 股分红通常为年度或半年度，并非按季度披露，这会导致大量股票 DPS_TTM 被错误置为缺失，且与“最近十二个月已公告每股分红”的定义不符。应按公告可得时间汇总最近十二个月实际已公告的现金分红，而不是强制四个季度报告期均存在记录。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "ROE_TTM 单位未按定义归一到分数。因子定义明确 ROE_TTM 为 fraction，但代码直接把 Wind 的 s_fa_roe_ttm 原值当作分数参与计算；该字段一般以百分比（%）存储，未除以 100 会使因子整体放大 100 倍，与目标口径不一致。应在 as-of 对齐前将 s_fa_roe_ttm 换算成分数（若原值为百分数则除以 100）。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["ROE_TTM 单位未按定义归一到分数。因子定义明确 ROE_TTM 为 fraction，但代码直接把 Wind 的 s_fa_roe_ttm 原值当作分数参与计算；该字段一般以百分比（%）存储，未除以 100 会使因子整体放大 100 倍，与目标口径不一致。应在 as-of 对齐前将 s_fa_roe_ttm 换算成分数（若原值为百分数则除以 100）。"], "warnings": [], "mapping": []}}}
跳过因子：InvestmentAccountingRateSensitivity；WindFieldsUnmapped: 无法在不改变原文机制的前提下构造日频截面因子：缺少可得的日频中国国债收益率冲击字段，无法形成每日利率变动；同时缺少FVTPL、FVOCI、AC会计分类占比及金融投资组合久期字段。若改用银行股日收益或市场指数日收益作为利率冲击代理，会引入内生性和无关波动，不再是原文的利率变动通过公允价值计量影响利润和净资产的机制；若仅用低频财报结构而无真实日频冲击参与，则不符合日频信号要求。因此如实拒绝，不重复上一方案。
跳过因子：LiabilityCostNIMAdvantage；WindFieldsUnmapped: 无法在给定 Wind 能力内构造与净息差负债成本机制直接相关的日频驱动。上一方案依赖的日频存单收益率、SHIBOR 和 LPR 字段不可得；现有日频表中没有可替代的银行负债成本、资产收益率或市场利率字段。若改用股价、估值、资金流或技术指标作日频代理，只会变成动量、反转或市场情绪信号，改变原文“负债成本降幅大于资产收益降幅→净息差改善”的经济机制。低频财报中的净息差和资产负债结构只能按报告期更新，无法让新增日频观测实际驱动该机制信号。
跳过因子：InterbankFundingRiskExposure；WindFieldsUnmapped: Wind 字典无法匹配：缺少日频银行行业指数收盘价字段 BANK_SECTOR_CLOSE：wind_catalog 中无行业指数行情表/字段，AShareEODPrices 为中国A股个股日行情；该变量属于行业汇总值，且不得用个股或行业分类自行合成指数，因此无法计算 DOWNSIDE_RETURN(BANK_SECTOR_CLOSE,1)。
本次没有成功提取到此研报的因子。

