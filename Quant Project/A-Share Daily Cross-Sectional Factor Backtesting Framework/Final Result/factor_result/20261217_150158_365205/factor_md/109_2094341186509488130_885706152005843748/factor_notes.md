# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：109_2094341186509488130_885706152005843748.md
状态：empty

跳过因子：HogCycleLossDurationExposure；WindFieldsUnmapped: 无法在给定 Wind 数据能力中构造原文机制所需的真实日频行业养殖利润/亏损持续期。候选核心要求使用日频生猪价格与玉米、豆粕等饲料成本合成行业日度养殖利润，并据此更新连续亏损天数；当前可用表仅为 A 股股票、财务、公告、资金流等数据，没有日频生猪价格、饲料成本或行业养殖利润字段。AShareEODPrices、AShareMoneyflow、AShareTechIndicators 等日频股票市场数据不能等价代理养殖户现金流压力、产能去化和养殖利润修复，使用它们会改变原文经济机制。AShareSalesSegment、AShareIncome 等低频财务数据只能提供生猪收入占比或成本暴露，且仅随报告期更新，不能驱动日频连续亏损状态。上一方案中的 HOG_FARMING_PROFIT 字段已确认无法映射，且不存在合理替代物理实现路径，因此如实拒绝而非强凑。
跳过因子：HogShortTermDemandSupplyTightness；WindFieldsUnmapped: 前次方案缺口未能在给定 Wind 能力范围内解决：缺少可映射的日频猪肉批发成交量、生猪屠宰量、生猪现货或期货价格数据。财务口径的生猪养殖收入占比虽可用于构造个股敞口，但仅为低频输入，无法单独产生日频信号；使用 A 股生猪养殖股票日收益替代猪价会把原文的猪肉供需—猪价—养殖盈利机制改成股票动量或行业轮动，原文未论证该机制，不能作为合规代理。因此该候选没有不改变经济机制且可观测的日频实现，依据 report_s7 也无法在不虚构数据的情况下完成日频截面因子，予以拒绝。
跳过因子：HolidayStockingDemandExposure；WindFieldsUnmapped: 原机制要求保留节假日备货事件，并以节前日度猪肉批发成交量、屠宰量或生猪价格等真实日频需求/价格观测触发信号，再用个股生猪收入占比构造截面敞口。现有 Wind 能力清单没有可直接映射的日度猪肉批发量、屠宰量或生猪现货/期货价格字段；仅用 A 股日行情、资金流或技术指标替代猪价/猪肉需求会改变原文机制，变成行业动量或交易情绪因子。节假日窗口依赖日历触发，而用日历制造信号变化不符合日频机制要求；AShareSalesSegment 与 AShareIncome 只能提供低频生猪收入占比。因此缺少与原文机制直接相关的真实日频观测实际参与计算或触发判断，不能在不虚构数据、不更换经济机制的前提下构造合格的日频截面因子。
跳过因子：FeedCostPressureExposure；ReviewBlocked: 饲料行业成员识别硬编码了申万数值代码 801014，并依赖 sw_ind_code 中含“饲料”文本，但该字段是数值行业代码，文本匹配分支基本不会触发。AShareSWIndustriesClass 未给出行业名称或分类版本，801014 仅在部分申万分类版本下对应饲料；若底层数据采用其他版本/口径（例如 SW2021 中饲料代码不同），会把错误行业当作饲料，导致饲料成员集合、共同冲击序列及全部因子系统性错误。应依据实际分类版本、用可核实的口径确定饲料行业标识，而非假定固定数字。
跳过因子：HogPriceExposureElasticity；ReviewBlocked: TOTAL_REVENUE 在同一报告期存在多个 statement_type 时，代码按排序保留第一条，可能取到母公司口径而非合并口径营业收入，使收入占比的分母错误。需依据 statement_type 的确定含义选取合并营业收入；若缺少 statement_type 枚举含义的可靠映射而无法实现，应报告为映射缺失。
跳过因子：PoultryPriceExposureElasticity；ReviewBlocked: 判定肉鸡/黄鸡养殖或加工行业成员所需的 wind_ind_code 业务映射在给定口径中无依据，AShareIndustriesClass 的行业成员标记无法可靠构造；需补充行业代码映射依据或指定可用的成员判定字段，同时按 entry_dt/remove_dt/cur_sign 做观察日可得性对齐。
本次没有成功提取到此研报的因子。

