# Wind A 股数据表索引

共 98 张表，按表统计 2,494 个字段。按业务用途选择候选表，再到[表字段字典](wind_table_fields.md)核对字段名称、类型和口径。表名保留原始拼写和大小写。

## 行情、交易与收益

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareEODPrices` | 中国A 股日行情 | 23 | 复权价格、涨跌幅、成交量与成交金额 |
| `AShareEODDerivativeIndicator` | 中国A 股日行情估值指标 | 39 | 流通市值、换手率、估值和涨跌停状态 |
| `AShareTechIndicators` | A 股技术指标 | 26 | 成交额均线、成交量相对强弱和波动 |
| `AShareWeeklyYield` | 中国A 股周收益率 | 14 | 周收益统计、周成交额和周贝塔 |
| `AShareMonthlyYield` | 中国A 股月收益率 | 18 | 月收益统计、月成交额和月贝塔 |
| `AShareYield` | A 股收益率 | 41 | 周月超额收益指标与成交量 |
| `AShareBlockTrade` | 中国A 股大宗交易数据 | 12 | 大宗成交金额、笔数及买卖营业部 |
| `AShareStrangeTrade` | 中国A 股证券交易异动营业部买卖信息 | 13 | 异动期间营业部买卖金额 |
| `AShareTradingSuspension` | 中国A 股停复牌信息 | 9 | 停牌原因、停复牌日期 |
| `AShareCalendar` | 中国A 股交易日历 | 5 | 按交易所确定交易日 |

## 资金流向与融资融券

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareMoneyflow` | 中国A 股资金流向数据 | 100 | 机构、大户、中户和散户买卖及尾盘资金流向 |
| `AShareL2Indicators` | 中国A 股Level2 指标 | 24 | 委买量、委差与大单交易 |
| `AShareMarginTrade` | 中国A 股融资融券交易明细 | 28 | 个券融资买入、融券偿还与两融余额 |
| `AShareMarginTradeSum` | 中国A 股融资融券交易汇总 | 11 | 交易所两融余额及买入额汇总 |
| `AShareMarginSubject` | 中国A 股融资融券标的及担保物 | 10 | 标的资格、担保物折算率及生效区间 |
| `AShareMarginShortFeeRate` | A股融资融券费率 | 7 | 费率项目、发布方和生效日 |

## 财务报表与经营指标

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareBalanceSheet` | 中国A 股资产负债表 | 163 | 资产、负债、应收应付与股东权益 |
| `AShareIncome` | 中国A 股利润表 | 95 | 营业收入、成本与净利润 |
| `AShareCashFlow` | 中国A 股现金流量表 | 117 | 经营、投资及筹资活动现金流 |
| `AShareFinancialIndicator` | 中国A 股财务指标 | 172 | 盈利能力、周转效率、偿债能力及研发费用 |
| `AShareTTMAndMRQ` | 中国A 股TTM 与MRQ | 75 | 滚动四季回报率、最近季度资产与负债 |
| `AShareTTMHistory` | A股TTM指标历史数据(WINDCODE) | 14 | 历史滚动四季收入、利润和现金流 |
| `AShareSalesSegment` | 中国A 股主营业务构成 | 11 | 按主营业务项目拆分收入、成本和利润 |
| `AShareFinancialExpense` | 中国A 股财务费用明细 | 14 | 汇兑损益和手续费 |
| `AShareBankIndicator` | 中国A 股银行专用指标 | 70 | 不良贷款、资本充足率及利息收入 |
| `AShareIBrokerIndicator` | 中国A 股券商专用指标 | 32 | 券商杠杆、资产周转和受托资金 |
| `AShareInsuranceIndicator` | 中国A 股保险专用指标 | 32 | 实际资本、寿险有效业务及新业务价值 |
| `AShareMonthlyReportsofBrokers` | 中国A 股券商月报 | 16 | 券商月度净利润与股东权益 |

## 业绩披露、盈利预测与评级

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareIssuingDatePredict` | 中国A 股定期报告披露日期 | 10 | 预计、实际及更正披露日期 |
| `AShareProfitExpress` | 中国A 股业绩快报 | 16 | 快报利润、每股收益及同比基数 |
| `AShareProfitNotice` | 中国A 股业绩预告 | 15 | 预告净利润变动区间与预告类型 |
| `AShareAuditOpinion` | 中国A 股审计意见 | 9 | 审计结果、会计师事务所与签字会计师 |
| `AShareEarningEst` | 中国A 股盈利预测明细 | 42 | 分析师盈利预测与预期回报率 |
| `AShareConsensusData` | 中国A 股盈利预测汇总 | 95 | 预测均值、分歧及调整家数 |
| `AShareConsensusRollingData` | 一致预测个股滚动指标 | 23 | 按基准年度和预测类型查询滚动指标 |
| `AShareStockRating` | 中国A 股投资评级明细 | 21 | 单次评级、目标价及评级变动方向 |
| `AShareStockRatingConsus` | 中国A 股投资评级汇总 | 18 | 一致目标价、覆盖机构数和评级调整家数 |
| `AShareISParticipant` | 中国A 股机构调研参与主体 | 8 | 按调研事件关联参与机构和人员 |

## 股本、股东与分红

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareCapitalization` | 中国A 股股本 | 57 | 总股本、流通股本和变动日期 |
| `AShareCapitalizationView` | 中国A 股股本View | 50 | 按除权日或上市日追踪股本结构 |
| `AShareFreeFloat` | 中国A 股自由流通股本 | 8 | 自由流通股本及变动日期 |
| `AShareFreeFloatCalendar` | 中国A 股限售股流通日历 | 11 | 限售股上市日期与上市数量 |
| `AShareCompRestricted` | 中国A 股限售股解禁公司明细 | 11 | 按股东查看解禁数量和占总股本比例 |
| `AShareHolderNumber` | 中国A 股股东户数 | 8 | 股东总户数及 A 股股东户数 |
| `AShareFloatHolder` | 中国A 股流通股东 | 10 | 流通股东身份与持股数量 |
| `AShareInsideHolder` | 中国A 股内部人持股变动(中国A 股前十大股东) | 16 | 前十大股东持股性质与变动 |
| `AShareinstHolderDerData` | 中国A 股机构持股衍生数据 | 11 | 机构股东持股数和持股比例 |
| `AShareMjrHolderTrade` | 中国A 股重要股东增减持 | 18 | 重要股东买卖方向、数量和均价 |
| `AShareMajorHolderPlanHold` | 中国A 股大股东增持计划 | 17 | 大股东增持计划起始日和触发价格 |
| `AShareEquityPledgeInfo` | 中国A 股股权质押信息 | 23 | 累计质押股数与解押情况 |
| `AShareEquityRelationships` | 中国A 股股权关系 | 17 | 实际控制人身份和控制关系 |
| `AShareDividend` | 中国A 股分红 | 28 | 每股派息、送转及公告时间 |
| `AShareEXRightDividendRecord` | 中国A 股除权除息记录 | 15 | 除权除息涉及的送股、派息和增发比例 |

## 证券资料、行业与板块

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareDescription` | 中国A 股基本资料 | 19 | 证券代码、公司标识与互联互通范围 |
| `AShareIntroduction` | 中国A 股公司简介 | 22 | 经营范围、法人代表和员工人数 |
| `ASharePreviousName` | 中国A 股证券曾用名 | 9 | 历史证券简称及有效区间 |
| `AShareST` | 中国A 股特别处理 | 8 | 特别处理类型、实施及撤销日期 |
| `AShareOwnership` | 中国A 股企业所有制板块 | 9 | 企业所有制板块及归属区间 |
| `AShareRegional` | 中国A 股企业地域板块 | 9 | 企业地域板块及归属区间 |
| `AShareConseption` | 中国A 股Wind 概念板块 | 9 | 概念板块名称、代码及成分变动 |
| `AShareIndustriesClass` | 中国A 股Wind 行业分类 | 9 | Wind 行业代码与归属区间 |
| `AShareIndustriesClassView` | 中国A 股Wind 行业分类View | 10 | Wind 行业名称、代码与归属区间 |
| `AShareIndustriesClassCITICS` | 中国A 股中信行业分类 | 9 | 中信行业归属及调整日期 |
| `AShareSWIndustriesClass` | 申万行业分类 | 8 | 申万行业归属及调整日期 |
| `AShareCSIndustriesClass` | 中国A 股中证行业成分明细 | 8 | 中证行业成分纳入与剔除日期 |
| `AShareGICSIndustriesClass` | 中信标普GICS 行业分类 | 8 | GICS 行业归属及调整日期 |
| `AShareSECIndustriesClass` | 中国A 股证监会行业分类 | 8 | 证监会行业代码及归属区间 |
| `AShareSECNIndustriesClass` | 中国A 股证监会新行业分类 | 8 | 证监会新行业代码及归属区间 |
| `AShareIndustriesCode` | 行业代码 | 10 | 行业代码、名称、别名和有效性 |
| `AShareTypeCode` | 类型编码表 | 7 | 类型代码与类型名称对照 |

## 公告、治理与股权激励

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareAnnInf` | 沪深公司公告信息 | 11 | 按标题、栏目及证券标识定位公告链接 |
| `AShareCompanyfilings` | 中国A 股公司公告 | 7 | 公告标题与摘要 |
| `AShareMajorEvent` | 中国A 股重大事件表 | 10 | 事件类型、内容、发生日及披露日 |
| `AShareIllegality` | 中国A股违规事件 | 18 | 违规行为、处罚金额和市场禁入期限 |
| `AShareRegInv` | 中国A股立案调查 | 11 | 调查机构、原因及结束公告日 |
| `AShareRalatedTrade` | 中国A 股关联交易 | 12 | 关联方关系、交易金额和结算方式 |
| `AShareManagement` | 中国A 股公司管理层成员 | 15 | 管理层履历、学历和任职日期 |
| `AShareManagementHoldReward` | 中国A 股公司管理层持股及报酬 | 11 | 管理层职位、持股与报酬 |
| `AShareInsiderTrade` | 中国A 股内部人交易 | 15 | 内部人交易变动、原因及管理层关系 |
| `AShareIncDescription` | 中国A 股股权激励基本资料 | 25 | 激励类型、对象与实施日期 |
| `AShareIncQuantityDetails` | 中国A 股股权激励数量明细 | 10 | 按人员查看授予数量与分配比例 |
| `AShareIncQuantityPrice` | 中国A 股股权激励数量与价格 | 13 | 激励数量、未行权期权和行权价格 |
| `AShareIncExercisePct` | 中国A 股股权激励行权比例 | 8 | 分期行权比例与等待时间 |
| `AShareIncExecQtyPri` | 中国A 股股权激励行权数量与价格 | 9 | 个人实际行权日期、价格和数量 |

## 发行、配售与资本运作

| 表名 | 中文名称 | 字段数 | 主要用途 |
| --- | --- | ---: | --- |
| `AShareIPO` | 中国A 股首次公开发行数据 | 59 | 首发询价、申购安排和发行结果 |
| `AShareIssueCommAudit` | 中国A 股发行审核一览 | 16 | 发行审核结果及被否原因 |
| `AShareAgency` | 中国A 股发行中介机构 | 12 | 发行中介机构及合作区间 |
| `AShareLeadUnderwriter` | 中国A 股发行主承销商 | 23 | 主承销商、募集金额和承销费用 |
| `ASharePlacementDetails` | 中国A 股网下配售机构获配明细 | 22 | 网下投资者申购及获配情况 |
| `ASharePlacementInfo` | 股票发行配售统计 | 11 | 按投资者类型汇总申购与配售数量 |
| `AShareRightIssue` | 中国A 股配股 | 33 | 配股比例、预计募资与认购方式 |
| `AShareSEO` | 中国A 股增发 | 65 | 增发定价、发行市盈率与认购方式 |
| `AShareStockSwap` | 中国A 股股票置换 | 36 | 换股方标识、实施及上市公告 |
| `AShareCapitalOperation` | 中国A 股资本运作 | 12 | 参股投资金额、持股数量和期末账面值 |
| `AShareCompanyHoldShares` | 中国A 股控股参股 | 18 | 控股参股关系、持股比例与表决权 |
| `AShareEquityTransfer` | 中国A 股股权转让 | 31 | 股权转让比例、数量和公告进度 |
| `AShareMergersAcquisitions` | 中国A 股收购兼并 | 16 | 并购交易双方与交易金额 |
| `AShareRestructuringEvents` | 中国A 股重大重组事件 | 47 | 重组类型、评估方法和增值率 |
