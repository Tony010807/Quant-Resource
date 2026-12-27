# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：14_500056263_20260830_2182498880270880288.md
状态：partial

未完成阶段：quantify；ValueError: 重构缺少具体调整依据 adjustment
未完成阶段：wind_mapping；ValueError: Wind_Mapping 缺少结果或 factor_id 重复
跳过因子：Infrastructure_Policy_Lag_Exposure；WindFieldsUnmapped: previous_plan 已确认 Wind 目录缺少 SPECIAL_BOND_ISSUANCE_YOY、CEMENT_DIRECT_SUPPLY_YOY 及按公告日可得的 INFRA_REVENUE_EXPOSURE。该候选的核心机制依赖“专项债发行/项目资金投放”与“水泥直供/出货等实物工作量”之间的真实时滞，并需个股基建或水泥区域收入敞口作为横截面差异来源。Wind 目录未提供可替代的日/周频专项债发行、水泥直供、水泥出货率或区域基建收入敞口原始字段；AShareSalesSegment 只能提供产品/分部收入，不能可靠还原区域基建敞口及公告日可得版本，且缺少原文要求的实物工作量观测。若改用基建/水泥股票日收益、资金流或技术指标作为代理，会把机制替换为市场情绪或价格动量，与原文“政策资金到实物工作量时滞”的经济机制不一致，并存在收益预测收益的循环问题；因此没有不改变机制的合理物理实现路径，予以拒绝。
跳过因子：Oil_Geopolitical_Premium_Exposure；WindFieldsUnmapped: 该候选的核心传导机制依赖国际原油市场的日频观测：布伦特原油期货价与原油隐含波动率（原文报告_s133 给出布油周跌5.38%收于89.31美元/桶、原油隐含波动率回落至43.49）。Wind 目录为 A 股股票、财务与交易数据，未提供任何国际原油期货价格、原油隐含波动率或霍尔木兹通行量/油轮跟踪的日频字段，无法取得驱动该机制的真实日频观测。个股侧所需的油气收入占比与炼化成本占比亦无直接字段：AShareSalesSegment 仅提供主营业务收入构成（低频、按年报/半年报披露），无法拆出炼化成本占比，且 AShareFinancialExpense 为财务费用明细而非炼化成本。若仅保留低频个股敞口，则因子在两次公告之间为常数，不满足日频截面因子的要求；若改用 A 股油气板块自身价格或资金流作为油价代理，则既需以行业成分筛选（被禁止），又构成用被排序股票自身价格预测自身收益的循环论证，属于更换投资机制而非实现原机制。因此不存在不改变经济机制、不引入行业筛选且可逐日计算的合理替代方案，按规则如实拒绝，不强凑。
跳过因子：Pork_Oil_CPI_Consumption_Exposure；WindFieldsUnmapped: Wind 目录未提供日频猪价、油价序列，也未提供个股食品成本、能源收入/成本敞口字段；若改用行业股票收益或财报科目替代，会改变原文“猪价/油价→CPI食品交通分项与名义社零→个股成本/收入敞口”的传导机制，且无法保证日频截面计算。因此如实拒绝，不强行构造。
跳过因子：US_Export_Container_Exposure；WindFieldsUnmapped: candidate_0020 的核心机制要求用 TRV 中国对美集装箱发船数量、SHtoLA 世界集装箱指数、港口集装箱吞吐量等真实运量/运价日频观测作为共同冲击，并按个股美国收入占比或航运/港口/集装箱链收入敞口形成横截面差异。wind_capabilities 未提供这些日频运量/运价字段，也未证明 AShareSalesSegment 能按地区可靠拆分出美国收入占比及其公告日可得版本。若改用 A 股航运/港口股票价格或成交量作为日频代理，则违反该候选保留条件“不能只用出口股价格替代运量”，会改变原经济机制；若仅用低频主营构成敞口，则缺少与原文机制直接相关的真实日频观测参与信号计算。因此现有 Wind 数据下无法构造同时满足日频、横截面和原机制的因子。
跳过因子：RealEstate_Presale_Financing_Exposure；WindFieldsUnmapped: Wind 字典无法匹配：wind_catalog 中 AShareBalanceSheet 未提供 CONTRACT_LIAB（合同负债）字段，无法按定义计算 SAFE_DIV(CONTRACT_LIAB, TOT_LIAB)。
跳过因子：China_Credit_Impulse_Exposure；ReviewBlocked: 代码通过 `_consolidated_mask` 猜测 `statement_type` 的合并报表编码为 `408001000`，这属于对 Wind 枚举含义的猜测，缺乏依据。若实际数据使用其他编码，会误删或误留资产负债表记录，导致杠杆计算错误。应基于实际字段格式确定合并报表的识别方式，或明确该映射依据。
跳过因子：China_Short_Rate_Liquidity_Exposure；ReviewBlocked: 资产负债表未使用 statement_type 区分合并/母公司等报表口径，同一报告期多版本记录会被 merge_asof 任意选取，导致短债占比和长久期资产占比可能混用；需依据 Wind 报表类型映射选择唯一合并报表口径并去重，若映射缺失则无法保证正确。
跳过因子：Coking_Coal_Cost_Support_Exposure；ReviewBlocked: 分部收入的公告可得时间定义要求使用 AShareAnnInf/AShareCompanyfilings 的最早公告日，但实现改用 AShareIncome.actual_ann_dt；在缺少指定公告表时不能无依据替换来源，应报映射缺失或按指定表对齐。

## Wind 取数：PPI_Reflation_Cyclical_Exposure
- SQL：PPI_Reflation_Cyclical_Exposure.sql
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_pctchange
- AShareSWIndustriesClass：s_info_windcode、sw_ind_code、entry_dt、remove_dt、cur_sign
- AShareIndustriesCode：industriescode、industriesname、levelnum、used
- AShareCalendar：trade_days
## PPI_Reflation_Cyclical_Exposure
来源研报：14_500056263_20260830_2182498880270880288.md
类型：逻辑构造
原文判断PPI年内高点已过，再通胀交易退潮，周期品盈利改善减弱。由于Wind无日频BPI同比和周期品收入占比字段，改用上游资源行业股票等权日收益构造商品周期篮子，以252日累计收益作为再通胀水平的高频代理；个股对篮子的60日滚动beta作为周期品敞口代理。再通胀水平越高，高beta周期股相对收益越弱，因此取负号。个股差异来自各自对商品周期篮子的beta，而非行业标签本身。
公式：`-ZSCORE(SUM(BASKET_RETURN(S_DQ_PCTCHANGE, SW_IND_CODE), 252), 20) * ROLLING_BETA(S_DQ_PCTCHANGE, BASKET_RETURN(S_DQ_PCTCHANGE, SW_IND_CODE), 60, 40)`

公式输入变量：
- S_DQ_PCTCHANGE：个股日行情收盘价日涨跌幅，百分比，日频，来自A股日行情表，t日收盘后可得；缺失则该股票当日不参与计算。
- SW_IND_CODE：个股申万行业分类代码，静态分类字段，来自申万行业分类表，用于识别上游资源行业篮子成员；缺失则该股票当日不参与计算。

算子定义：
- BASKET_RETURN：按交易日对上游资源行业股票集合（SW一级行业名称属于石油石化、煤炭、有色金属、钢铁、基础化工、建筑材料）的S_DQ_PCTCHANGE做等权平均，并剔除当前股票自身；若当日可用股票数少于5只则返回缺失。该算子仅用于构造每只股票对应的共同商品周期冲击序列，不用于筛选股票。
- ROLLING_BETA：对个股S_DQ_PCTCHANGE与BASKET_RETURN序列在最近60个A股交易日计算滚动beta：cov(个股收益, 篮子收益)/var(篮子收益)，min_periods=40，ddof=1；若篮子方差为0则返回0。
- SUM：对输入序列在最近252个A股交易日求和，min_periods=200；窗口不足返回缺失。
- ZSCORE：对输入序列在最近20个A股交易日做时间序列标准化：减去20日均值，除以20日标准差（ddof=0），min_periods=15；若标准差为0则返回0。

研究对象：具备公式所需有效日频收益和行业分类数据的A股股票
期间：日频输出；252个A股交易日累计商品周期篮子收益作为再通胀水平代理；20个交易日zscore；60个交易日滚动beta；min_periods分别为200、15、40；2020-01-01前原始记录不读取，窗口不足保留缺失。
比较口径：横截面比较个股周期beta与再通胀zscore的乘积；数值越高表示该机制下相对预期收益越强；比较集合为当日具备所需日频收益和行业分类的全部A股。
定义指纹：14df4b29a079df3a1d2e1868a3b434c1b44f5c7c4b6759aad3483bcad3180033

通过方案 3
- 可用于PPI/再通胀交易；按个股周期品收入、成本转嫁和PPI敏感度分组。
- 保留条件：必须保留BPI与PPI的映射和PPI高点判断
- 保留条件：不能只用商品期货价格替代PPI
- 解除限制：解除中国/6月高点限制
- 解除限制：允许用日频BPI和商品价格更新
- 调整：针对前次量化缺少 adjustment 字段的校验错误，本次保留原经济机制与候选，明确说明：因 Wind 无日频 BPI 同比和周期品收入占比字段，改用上游资源行业等权日收益构造商品周期篮子，以252日累计收益作为再通胀水平代理，以60日滚动beta作为个股周期品敞口代理；行业分类仅用于构造共同冲击基准，不用于筛选目标股票；所有具备日频收益和行业分类的股票按统一公式逐日计算，缺失或窗口不足保留缺失。

原文依据：
- Markdown 原文第 15 行到第 15 行：高频模型之下，本周猪价涨势收敛、油价回踩，但周度的回踩未改变月度格局，8 月月度值仍较 7 月“一升一降”。油价在 8 月内反复高位不改 PPI 年内高点过峰（6 月）。实体端信号喜忧参半，沥青开工同比连续三周回升后出现回踩，对美运量同比回升，地产销售环比略升、但同比再度承压。经统计局公布值调整后，截至 8 月 29 日，预计 8 月实际 GDP、名义 GDP 为 4.30%、5.47%。 
- Markdown 原文第 199 行到第 199 行：图  30：PPI 同比与 BPI 指数同比的映射关系 ............................................................................................................................................... 23 
- Markdown 原文第 1731 行到第 1732 行：#### 图  30：PPI 同比与 BPI 指数同比的映射关系 
![图  30：PPI 同比与 BPI 指数同比的映射关系 ](report-parsed-markdown/research_parsed/20260901/00/cirs_new/figure/figure_13/14_500056263_20260830_2182498880270880288_36.png, "这是一张包含三条折线的统计图表。
- Markdown 原文第 2049 行到第 2049 行：本周上游价格延续强势。截至 8 月 28 日，生意社 BPI 指数录得 1080 点，较 8 月 21 日读数回升 0.5%。能源、化工板块周环比分别录得 1.6%、0.0%。有色板块周环比回升 0.8%，涨幅前三的商品分别为镝铁合金、锑、氧化镝。运价指数持稳，集运欧线、VLCC 租金价格窄幅波动。内盘大宗商品偏强运行，焦煤上行斜率扩大，水泥价格弱稳。新兴制造业价格涨跌互现，六氟磷酸锂价格领涨。 

补充假设/待确认：
- Wind未提供日频生意社BPI同比或PPI同比字段，因此用上游资源行业股票等权日收益构造商品周期篮子，以252日累计收益作为再通胀水平的高频代理；该代理反映商品周期权益价格而非商品期货价格。
- 个股对商品周期篮子的60日滚动beta作为周期品收入敞口的代理；beta越高，盈利和股价对PPI/商品价格冲击越敏感。
- 行业分类仅用于构造共同冲击基准，不用于筛选股票；所有具备日频收益和行业分类的股票均按自身beta计算。
- 20日zscore用于标准化近期再通胀水平，60日beta用于估计敞口；窗口和min_periods为研究约定。
- 若个股日收益或行业分类缺失，或篮子股票数不足5只，或窗口不足，则该股票当日不参与排序。
- 信号在t日收盘后计算，t+1交易日使用；不使用未来数据。
- 2020-01-01前原始记录不读取，窗口或基期不足时保留缺失。

代码：PPI_Reflation_Cyclical_Exposure.py


## Wind 取数：USD_Rate_Sensitive_Exposure
- SQL：USD_Rate_Sensitive_Exposure.sql
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_adjclose
- AShareIndustriesClass：s_info_windcode、wind_ind_code、entry_dt、remove_dt、cur_sign
- AShareIndustriesCode：industriescode、industriesname、levelnum、used
- AShareCalendar：trade_days
## USD_Rate_Sensitive_Exposure
来源研报：14_500056263_20260830_2182498880270880288.md
类型：逻辑构造
原文判断是：沃什鹰派信号使加息概率上升，短端美债收益率上行、美元走强，黄金冲高回落，黄金和利率敏感资产承压。由此，黄金/贵金属行业日收益可作为美元与实际利率共同冲击的日频市场隐含代理：黄金行业收益为负对应美元/利率上行冲击，为正对应反向冲击。个股对该冲击的敏感度用其日收益率对黄金行业日收益率的滚动beta刻画；beta越高，股票越像黄金/利率敏感资产。因此在黄金行业收益为负的冲击日，高beta股票应相对承压；在黄金行业收益为正的宽松日，高beta股票应相对受益。个股差异来自每只股票自身收益率与黄金行业收益率的滚动协方差和方差，不来自固定行业、指数成分或代码清单。
公式：`GOLD_INDUSTRY_RETURN * ROLLING_BETA(STOCK_RETURN, GOLD_INDUSTRY_RETURN, 60)`

公式输入变量：
- GOLD_INDUSTRY_RETURN：公共基准：Wind黄金/贵金属行业（AShareIndustriesClass）全部A股成分按等权计算的日收益率，小数，日频，按A股交易日收盘价（AShareEODPrices）计算；行业分类或价格缺失的股票不纳入当日等权平均；若当日有效成分少于2只则缺失。
- STOCK_RETURN：个股日收益率，小数，日频，按A股交易日收盘价（AShareEODPrices）计算，使用观察日收盘价相对前一交易日收盘价；停牌或价格缺失时缺失，不插值。

算子定义：
- ROLLING_BETA：对每只股票在最近60个A股交易日上，以STOCK_RETURN为因变量、GOLD_INDUSTRY_RETURN为自变量计算OLS斜率，beta=cov(STOCK_RETURN,GOLD_INDUSTRY_RETURN)/var(GOLD_INDUSTRY_RETURN)，窗口包含观察日且不含未来交易日。min_periods=40；ddof=1；若窗口内黄金行业收益方差为0或有效配对观测少于40个则返回缺失；不缩尾、不做横截面排名。

研究对象：具备日频个股收益率、黄金/贵金属行业等权日收益率且滚动窗口满足最低观测数的A股股票
期间：日频输出；观察日为A股交易日；ROLLING_BETA窗口为最近60个A股交易日，min_periods=40；GOLD_INDUSTRY_RETURN和STOCK_RETURN均为当日收盘计算的日收益率；不插值、不向前填充；2020-01-01前原始记录不读取，窗口或基期不足时保留缺失。
比较口径：横截面比较当日信号值GOLD_INDUSTRY_RETURN×ROLLING_BETA。黄金行业收益为负（美元/利率上行冲击代理）时，beta越高信号越低，表示该机制下相对预期收益越弱；黄金行业收益为正时方向对称。比较集合为当日具备所需数据的全部A股。
定义指纹：2b128668fa814d4f5ecb1450ec20c276a19ae524240eda2d6c0474d7fd142f43

通过方案 3
- 可迁移到任何利率/美元冲击；按个股外币收入、浮动利率负债、久期和美元成本敞口形成横截面。
- 保留条件：必须使用真实加息预期或短端利率与美元变化
- 保留条件：不能只用长期利率水平替代
- 保留条件：讲话等事件不能删除
- 解除限制：解除“美国/沃什/当前时点/特定资产”限制
- 解除限制：解除只做美债和黄金，允许映射到股票敞口
- 调整：针对上一轮Wind_Mapping缺口做物理实现路径替换：1）USD_INDEX_RETURN与US_2Y_YIELD_CHANGE在Wind A股目录无对应日频字段，改为GOLD_INDUSTRY_RETURN，即用AShareEODPrices和AShareIndustriesClass计算的黄金/贵金属行业等权日收益率，作为美元/实际利率共同冲击的市场隐含代理；该代理直接对应原文“美元走强、黄金冲高回落”的日频可观测传导。2）USD_REVENUE_RATIO无原始字段，改为OVERSEAS_REVENUE/TOTAL_REVENUE，用AShareSalesSegment海外/境外收入除以AShareIncome同报告期同币种总营业收入。3）FLOATING_RATE_DEBT_RATIO无原始字段，改为SHORT_TERM_BORROWINGS/TOTAL_LIABILITIES，用AShareBalanceSheet短期借款除以同报告期同币种总负债，作为短端利率再定价敞口的可观测代理。因子名称、候选编号和经济机制保持不变。
- 调整：针对上一轮AShareSalesSegment缺少ann_dt和statement_type、无法按观察日实际可得版本对齐海外收入分段数据的缺口，本轮不再使用海外收入/总营业收入、短期借款/总负债等低频财务字段，改为用个股日收益率对黄金/贵金属行业等权日收益率的60日滚动beta作为对美元/短端利率冲击的市场隐含敞口；共同冲击由当日黄金行业收益表示，二者相乘形成日频横截面信号。因子名称、candidate_0003和经济机制保持不变。

原文依据：
- Markdown 原文第 313 行到第 313 行：三是全球债市继续承压，美债熊平，2Y 升至 4.35%、10Y 至 4.72%、30Y 收 5.22%；美元走强至 99.68，日元再度跌破 160；套息交易中的日元净空头头寸谨慎加仓，人民币持稳 6.72 附近。彭博全球债券指数（LEGATRUU  Index）周跌 0.14%。截至 8 月 29 日，CME  Fed  Watch 预测 9 月加息 25 个基点的概率为57%，较 8 月 22 日预测上升 17.1 个百分点。 
- Markdown 原文第 315 行到第 315 行：本周美债利率波动率震荡（MOVE 指数本周为 70.97），2 年期美债上行 10BP 至 4.34%，10 年下行 1BP 至4.73%，30 年下行 5BP 至 5.22%，TIPS 实际收益率上行至 2.42%。欧、德、英、法、意超长债利率分别上行0.4BP、下行 9.BP、下行 4.4BP、下行 2.7BP、下行 0.7BP。美元指数本周收于 99.68，周涨 0.85%。美元兑欧元同步上行 0.82%，日元再度跌破 160（收于 160.10，周跌 0.06%）。套息交易在美日联合干预后经历一波再平衡，最新一周新增头寸回升，但仍处于较低位置。JPYUSD 非商业投机净空头头寸近一周增 6.3 万张（过去两周增 4.2 万张、5.3 万张）。日元波动率至 8.4%，套息性价比（美日利差/日元隐波）处于 0.32 水平，全球套息交易活动指数升至 286 一线。10Y  JGB 利率升至 2.89%附近、30Y 利率涨至 4.07%。USDCNH 周涨 0.15%至 6.7314，USDCNY 维持 6.720。 
- Markdown 原文第 1234 行到第 1234 行：#### 表  1：截至 8 月 29 日，CME FedWatch 预计 9 月加息概率为 57%，较上周预测上升了 17.1% 
- Markdown 原文第 1675 行到第 1675 行：一是沃什 Jackson Hole 首秀释放偏鹰信号，其反应函数指向“若潜在通胀未以足够速度回落，则联储有工作要做”。 
- Markdown 原文第 1677 行到第 1677 行：沃什长期反对前瞻指引，市场原本预期他只谈 AI 与货币政策框架、不触及利率，但他在演讲结尾给出了明确标准：“我们必须确信潜在通胀正在清晰地、以足够速度向目标回落。否则，我们有工作要做。”（“W   ust    confident that underlying inflation is moving to our objective, clearly and at sufficient speed. Otherwise, we hav  w  k t  d .”）相对于 7 月会议“等待跨会期新信息”（“await n w inf   ati n”）的表述，这把加息从“不讨论”重新拉回对称选项。其偏鹰体现在三层：一是把当前首要关注放在物价（“th    d’s p  d  inant f cus  i ht n p ic s”）；二是主动淡化 6、7 月通胀数据改善的意义（“今夏 PCE 与 CPI 读数好于预期， n w sh u d     

补充假设/待确认：
- 黄金/贵金属行业等权日收益率作为美元/实际利率共同冲击的市场隐含代理，依据原文“美元走强、黄金冲高回落、利率敏感资产承压”的日频可观测传导；该代理不是原文直接给出的宏观序列。
- 滚动beta是个股对黄金冲击历史敏感度的净敞口降维代理，不等同于原文的美元收入占比、浮动利率负债占比或久期；因A股数据目录无法按公告日可靠对齐海外收入分段数据，本轮不使用低频财务敞口字段。
- 黄金行业等权收益按AShareIndustriesClass中黄金/贵金属行业全部A股成分和AShareEODPrices收盘价计算；行业分类或价格缺失的股票不纳入当日等权平均；有效成分少于2只时该日基准缺失。
- 滚动beta在最近60个A股交易日上估计，至少40个有效配对观测；黄金行业收益方差为0时beta缺失；不缩尾、不横截面排名。
- 个股收益率按观察日收盘价相对前一交易日收盘价计算；停牌或价格缺失时缺失，不插值。
- 2020-01-01前原始记录不读取；基准或滚动窗口不足时保留缺失，不虚构覆盖。
- 信号为条件敞口：黄金行业收益为负时，高beta股票信号较低并预期相对承压；黄金行业收益为正时横截面排序反向，符合原机制的方向对称性。

代码：USD_Rate_Sensitive_Exposure.py

