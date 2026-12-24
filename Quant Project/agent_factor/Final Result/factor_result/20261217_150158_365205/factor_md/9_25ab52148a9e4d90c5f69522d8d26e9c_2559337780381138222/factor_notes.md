# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：9_25ab52148a9e4d90c5f69522d8d26e9c_2559337780381138222.md
状态：partial

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "代码将所有 event_count==0 的行强制置 0，导致在铜连接分部收入缺失、营业收入缺失或非正时仍输出 0；这违反 SAFE_DIVIDE 的“分母不大于0返回缺失”和“营业收入缺失或零则信号缺失”。应去掉该无条件置0，保留乘法结果：事件为0且比率有效时为0，比率无效时为缺失。；最近一期报告期仅从铜连接分部匹配行中选取，未考虑最新一期主营业务构成已披露但其中没有铜连接分部的情况，会错误沿用旧报告期收入。应以全部主营业务构成行确定最近已披露报告期，再在该报告期内筛选铜连接分部并合计；该期未披露相关分部则缺失。；股票池由历史上曾出现铜连接分部的证券固定组成，并对所有日期回填，导致首次披露前、停止披露后或退市后仍产生输出。应按每日最近一期已披露主营业务构成中确有铜连接分部的股票确定计算对象，覆盖随日期变化，缺失期间保留缺失。；营业收入在同一证券、报告期、公告日下直接取 statement_type 的最大值作为合计口径，属于对报表类型的无依据猜测，可能误选母公司报表、单季报表或调整前数据。应按合并报表等明确口径筛选 statement_type，不得用 max 代替。；分部收入关键词包含 Retimer，但最终定义的分部收入为 DAC/AEC、Cable Backplane、高速/正交连接器等铜连接产品收入合计；将 Retimer 收入计入会扩大个股敞口。应移除 Retimer，或仅保留在公告事件关键词中。；输出日期硬编码从 2020-01-01 开始，定义未要求该起始日，会误删更早的有效交易日。应按交易日历的全部有效日期输出，或使用任务明确给出的起始日。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["代码将所有 event_count==0 的行强制置 0，导致在铜连接分部收入缺失、营业收入缺失或非正时仍输出 0；这违反 SAFE_DIVIDE 的“分母不大于0返回缺失”和“营业收入缺失或零则信号缺失”。应去掉该无条件置0，保留乘法结果：事件为0且比率有效时为0，比率无效时为缺失。", "最近一期报告期仅从铜连接分部匹配行中选取，未考虑最新一期主营业务构成已披露但其中没有铜连接分部的情况，会错误沿用旧报告期收入。应以全部主营业务构成行确定最近已披露报告期，再在该报告期内筛选铜连接分部并合计；该期未披露相关分部则缺失。", "股票池由历史上曾出现铜连接分部的证券固定组成，并对所有日期回填，导致首次披露前、停止披露后或退市后仍产生输出。应按每日最近一期已披露主营业务构成中确有铜连接分部的股票确定计算对象，覆盖随日期变化，缺失期间保留缺失。", "营业收入在同一证券、报告期、公告日下直接取 statement_type 的最大值作为合计口径，属于对报表类型的无依据猜测，可能误选母公司报表、单季报表或调整前数据。应按合并报表等明确口径筛选 statement_type，不得用 max 代替。", "分部收入关键词包含 Retimer，但最终定义的分部收入为 DAC/AEC、Cable Backplane、高速/正交连接器等铜连接产品收入合计；将 Retimer 收入计入会扩大个股敞口。应移除 Retimer，或仅保留在公告事件关键词中。", "输出日期硬编码从 2020-01-01 开始，定义未要求该起始日，会误删更早的有效交易日。应按交易日历的全部有效日期输出，或使用任务明确给出的起始日。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "输出交易日被硬编码为仅保留 `trade_days_all >= 2020-01-01`，但因子定义与 period 口径均未规定起始日期，这会丢弃日历中2020年前的全部交易日、人为缩小输出行集。应输出交易日历中数据可覆盖的全部交易日（或数据自然覆盖范围），完整日历仅用于计算“次一交易日生效”。；营业收入将 `statement_type` 硬编码为 408001000/408005000 并直接断言其为“合并报表/合并报表（调整）”，属未经核实的枚举猜测；若实际字段取值与假设不符，会清空或错误混入（如单季/母公司）`oper_rev`，导致 total_revenue 口径错误。应按实际数据中的 statement_type 取值确定合并累计口径，不应硬编码猜测编码含义。；营业收入按 (instrument, report_period, ann_dt) 去重时保留最大 `opdate` 记录，再按 `ann_dt` 回填观察日；当同一 `ann_dt` 下存在晚于观察日的后续修订（更大的 opdate）时，会把未来修订的 `oper_rev` 用到更早日期，构成未来数据。应在对齐时要求记录的可得性（`ann_dt` 及代表可得性的 `opdate`）均不晚于观察日，只使用当时已公开的版本。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["输出交易日被硬编码为仅保留 `trade_days_all >= 2020-01-01`，但因子定义与 period 口径均未规定起始日期，这会丢弃日历中2020年前的全部交易日、人为缩小输出行集。应输出交易日历中数据可覆盖的全部交易日（或数据自然覆盖范围），完整日历仅用于计算“次一交易日生效”。", "营业收入将 `statement_type` 硬编码为 408001000/408005000 并直接断言其为“合并报表/合并报表（调整）”，属未经核实的枚举猜测；若实际字段取值与假设不符，会清空或错误混入（如单季/母公司）`oper_rev`，导致 total_revenue 口径错误。应按实际数据中的 statement_type 取值确定合并累计口径，不应硬编码猜测编码含义。", "营业收入按 (instrument, report_period, ann_dt) 去重时保留最大 `opdate` 记录，再按 `ann_dt` 回填观察日；当同一 `ann_dt` 下存在晚于观察日的后续修订（更大的 opdate）时，会把未来修订的 `oper_rev` 用到更早日期，构成未来数据。应在对齐时要求记录的可得性（`ann_dt` 及代表可得性的 `opdate`）均不晚于观察日，只使用当时已公开的版本。"], "warnings": [], "mapping": []}}}
跳过因子：LiquidCoolingIntensityEventExposure；ReviewBlocked: 硬编码 statement_type == '408001000' 作为合并报表口径缺少输入映射依据，可能误删或选错营业收入版本。建议依据明确的报表类型映射选择口径，无法确定时报告映射缺失而不是固定过滤。
跳过因子：ScaleUpSwitchChipEventExposure；ReviewBlocked: AShareIncome 的 statement_type 未参与分母计算，当前把同一报告期多口径 oper_rev 直接置缺失，会丢失大量有效营业收入；需提供并应用合并报表口径的 statement_type 映射来确定 TOTAL_OPERATING_REVENUE，若映射无依据则必须报 MAPPING。

## Wind 取数：NPOEngineCustomizationEventExposure
- SQL：NPOEngineCustomizationEventExposure.sql
- AShareAnnInf：s_info_windcode、ann_dt、n_info_title
- AShareSalesSegment：s_info_windcode、report_period、s_segment_item、s_segment_sales、opdate
- AShareIncome：s_info_windcode、report_period、ann_dt、statement_type、oper_rev、opdate
- AShareCalendar：trade_days
## NPOEngineCustomizationEventExposure
来源研报：9_25ab52148a9e4d90c5f69522d8d26e9c_2559337780381138222.md
类型：逻辑构造
NPO复用成熟可插拔供应链，良率更高、易维护、生态开放，在供应生态和实现难度上更具可行性；CSP非标定制需求向具备PIC设计能力的光引擎厂商集中，带动NPO订单、出货及上游器件价值量提升。个股差异来自NPO/光引擎/PIC相关收入占营业收入的比例：同一NPO订单、送样认证或CSP定制公告对敞口更高的股票预期弹性更大。
公式：`NPO_ENGINE_EVENT_COUNT * SAFE_DIVIDE(NPO_ENGINE_SEGMENT_REVENUE, TOTAL_OPERATING_REVENUE)`

公式输入变量：
- NPO_ENGINE_EVENT_COUNT：个股层面，观察日公告标题匹配NPO/近封装/光引擎/PIC/硅光/CSP/定制/送样/认证/订单/扩产等关键词的公告条数，单位条/日，公告日收盘后可得，次一交易日生效；无匹配为0。
- NPO_ENGINE_SEGMENT_REVENUE：个股最近一期已披露主营业务构成中NPO/光引擎/PIC相关产品收入合计，单位元，低频按公告日对齐；未披露相关分部则缺失。
- TOTAL_OPERATING_REVENUE：个股同一报告期营业收入合计，单位元，低频按公告日对齐；缺失或零则信号缺失。

算子定义：
- SAFE_DIVIDE：逐股逐日计算，分母大于0时返回分子/分母，否则返回缺失；不分组、不滚动、不排名。

研究对象：具备NPO/光引擎/PIC相关产品收入披露且当日有公告事件数据的A股股票
期间：日频输出；事件计数按公告日收盘后可得、次一交易日生效；收入与营业收入使用最近一期已披露报告期，缺失保留缺失。
比较口径：横截面比较：同一交易日按个股NPO/光引擎/PIC收入占营业收入比例乘以当日相关公告事件数排序。
定义指纹：d9376896cf8d4e1f10ce8cfb5fb9e8ff4e6278c3e1befd529998735b0399fac1

通过方案 1
- 不限定具体硅光平台或单一CSP客户；凡NPO作为可维护、可解耦的高速光引擎方案加速渗透，定制化能力与客户认证将成为厂商份额差异来源。
- 保留条件：NPO需在可维护性、良率、生态开放性上相对CPO或传统可插拔方案具备现实可行性。
- 保留条件：需求需具有CSP非标定制、高通道数和系统兼容性要求。
- 保留条件：标的需具备PIC设计、光引擎集成或相关上游器件能力。
- 解除限制：解除Tower等具体硅光平台及具体订单案例限制，保留平台能力和订单验证的一般机制。
- 解除限制：解除特定CSP客户限制，CSP非标定制是需求特征而非某一家客户专属事实。
- 解除限制：解除A股或国产供应链限制，具备PIC设计、光引擎集成和客户认证能力的上市股票均可纳入。

原文依据：
- Markdown 原文第 77 行到第 77 行：光模块：Scale-up 光互连向跨柜、集群化方向演进，打开光通信新增量。NPO 与 CPO 通过缩短电链路实现高带宽密度、低插损、低功耗与低  TCO，适配 Scale-up 场景高速互联需求。其中，NPO 方案可以复用成熟可插拔供应链，良率更高、易维护、生态开放，在供应生态和实现难度层面更具备可行性。NPO 光引擎定制属性强化，产业链价值量同步提升。 
- Markdown 原文第 842 行到第 842 行：## Scale-up 光引擎性能优势凸显，NPO 生态与量产优势更突出 
- Markdown 原文第 844 行到第 844 行：NPO 与 CPO 通过缩短电链路实现高带宽密度、低插损、低功耗与低  TCO，适配 Scale-up 场景高速互联需求。CPO 借助硅光集成工艺将光电芯片和交换机芯片封装在同一个基板上面，不再需要射频走线和 Redriver/Retimer 等器件，光引擎代替光模块成为光电转化主体。从第一性原理看，CPO  引擎最贴近芯片、性能与带宽密度天花板高，或为终极架构；但其异构集成复杂、良率偏低、生态封闭且需捆绑采购芯片与光器件，量产成熟度与 CSP 议价权受限。 
- Markdown 原文第 906 行到第 906 行：NPO 方案可以复用成熟可插拔供应链，良率更高、易维护、生态开放，在供应生态和实现难度层面更具备可行性。NPO 优势在于其灵活的模块化设计，其将 OE 置于芯片近端的 PCB 板上，同时引入 Socket 高速连接器，赋予了光引擎可脱卸特性。NPO 的设计既保留了高速互连的优势，又缓解了高集成度带来的维护难题，还实现了器件解耦，能够更好地兼容现有光模块供应链，成为当下较现实、具性价比的过渡乃至长期方案，商业化落地显著加速。 
- Markdown 原文第 1070 行到第 1070 行：超出铜缆覆盖范围后，单层全光互联较““铜+光”两层架构更具成本优势，NPO 又可进一步提升带宽密度和部署经济性。阿里云测算后认为，当 Scale-up 域超过 128  xPU、超出铜缆覆盖范围后，传统单层光互联成本低于““铜+光”两层架构。在此基础上，NPO将光引擎靠近主芯片部署，通过缩短高速 PCB 走线降低信号损耗及对 SerDes 能力的要求，并采用线性直驱取消 DSP/CDR，相较传统 FRO 可降低约 50%功耗及 110ns 时延。且随着 Scale-up 带宽提升，NPO 的高密度优势进一步凸显，未来可由 3.2T 升级至6.4T，有望提升大规模 Scale-up 光互联的经济性。 
- Markdown 原文第 1300 行到第 1300 行：## NPO 光引擎定制属性强化，产业链价值量同步提升 
- Markdown 原文第 1302 行到第 1302 行：光引擎高度定制属性强化，NPO 场景下 PIC 技术壁垒显著。CSP  客户产品型号高度非标，且对系统兼容性、性能一致性要求严苛，具备 PIC 设计能力的头部企业具备承接定制化需求的能力。Tower 为目前海外主流硅光平台，硅光子业务高速扩容，预计 27 年该业务将实现 13 亿美元收入，客户已以长期合同锁定产能；公司判断  NPO  将率先实现加速渗透，目前已斩获多笔订单。 

补充假设/待确认：
- NPO/PIC产品收入可能未单独披露，未披露则缺失，不虚构覆盖。
- 公告关键词分类为上游数据准备，不使用固定公司名单。
- CSP客户名称不进入公式，仅作为需求特征。
- 事件计数仅覆盖个股公告，行业级事件未转化为个股公告时不进入信号。

代码：NPOEngineCustomizationEventExposure.py


## Wind 取数：PassiveOpticalComponentContentEventExposure
- SQL：PassiveOpticalComponentContentEventExposure.sql
- AShareAnnInf：s_info_windcode、ann_dt、n_info_title
- AShareSalesSegment：s_info_windcode、report_period、s_segment_item、s_segment_sales、opdate
- AShareIncome：s_info_windcode、report_period、ann_dt、statement_type、oper_rev、opdate
- AShareCalendar：trade_days
## PassiveOpticalComponentContentEventExposure
来源研报：9_25ab52148a9e4d90c5f69522d8d26e9c_2559337780381138222.md
类型：逻辑构造
Scale-up NPO/CPO光引擎扩容，光引擎通道数和互联密度提升，单系统FAU、MPO连接器、保偏光纤等无源器件用量显著高于传统可插拔方案，上游无源器件厂商收入弹性提升。个股差异来自FAU/MPO/保偏光纤等无源器件收入占营业收入的比例：同一NPO/CPO光引擎订单或认证公告对无源器件敞口更高的股票预期弹性更大。
公式：`PASSIVE_OPTICAL_EVENT_COUNT * SAFE_DIVIDE(PASSIVE_OPTICAL_SEGMENT_REVENUE, TOTAL_OPERATING_REVENUE)`

公式输入变量：
- PASSIVE_OPTICAL_EVENT_COUNT：个股层面，观察日公告标题匹配FAU/MPO/保偏光纤/光纤阵列/光无源器件/NPO/CPO/光引擎/订单/中标/认证/扩产等关键词的公告条数，单位条/日，公告日收盘后可得，次一交易日生效；无匹配为0。
- PASSIVE_OPTICAL_SEGMENT_REVENUE：个股最近一期已披露主营业务构成中FAU、MPO、保偏光纤等光无源器件相关产品收入合计，单位元，低频按公告日对齐；未披露相关分部则缺失。
- TOTAL_OPERATING_REVENUE：个股同一报告期营业收入合计，单位元，低频按公告日对齐；缺失或零则信号缺失。

算子定义：
- SAFE_DIVIDE：逐股逐日计算，分母大于0时返回分子/分母，否则返回缺失；不分组、不滚动、不排名。

研究对象：具备FAU、MPO、保偏光纤等光无源器件收入披露且当日有公告事件数据的A股股票
期间：日频输出；事件计数按公告日收盘后可得、次一交易日生效；收入与营业收入使用最近一期已披露报告期，缺失保留缺失。
比较口径：横截面比较：同一交易日按个股FAU/MPO/保偏光纤等无源器件收入占营业收入比例乘以当日相关公告事件数排序。
定义指纹：93e1d9831ca5bb6e42d451400a4df18f8a7ff5dd7a42ba6dd61bee6062e09153

通过方案 1
- 不限定具体NPO或CPO路线及具体无源器件供应商；凡高通道数光引擎渗透，单系统无源器件含量上升，具备相关产品敞口的厂商受益。
- 保留条件：需出现NPO/CPO或高通道数高密度光引擎的规模化渗透。
- 保留条件：单系统无源器件用量需随通道数和互联密度提升而增加。
- 保留条件：标的需有FAU、MPO、保偏光纤等光无源器件业务敞口。
- 解除限制：解除具体PIC、CW光源、保偏光纤、MPO、FAU供应商限制，保留无源器件用量随通道密度提升的机制。
- 解除限制：解除A股或国产供应链限制，具备FAU、MPO、保偏光纤等无源器件业务敞口的上市股票均可纳入。
- 解除限制：解除“弹性显著高于传统可插拔”这一相对表述的具体倍数要求，保留单系统用量提升方向。

原文依据：
- Markdown 原文第 1338 行到第 1338 行：Scale-up  NPO/CPO  光引擎扩容拉动光通信全产业链景气，上游有源与无源器件同步受益。从 PIC、CW  光源等核心有源芯片，逐步延伸至保偏光纤、MPO  连接器、FAU 光纤阵列等无源环节。从用量弹性维度看，NPO/CPO  属于高通道数高密度光互联方案，单系统对  FAU、MPO  等无源器件的需求体量显著高于传统可插拔方案，相关细分赛道的业绩弹性更为突出。 
- Markdown 原文第 1343 行到第 1352 行：Module Connector
Host Connector
MPC36
SN²-MT Backplane Connector
FRONT PANEL Increased densification
SN²-MT Connectors
MID-BOARD Flexible and scalable
SN²-MT Mini MPOC
BACKPLANE Robust and repeatable
Optical Backplane Connector")
- Markdown 原文第 1356 行到第 1357 行：#### 图  39：外置激光源（ELS）部署形态方案 
![图  39：外置激光源（ELS）部署形态方案 ](report-parsed-markdown/research_parsed/20260901/00/cirs_new/figure/figure_3/9_25ab52148a9e4d90c5f69522d8d26e9c_2559337780381138222_43.png, "图片包含三行技术示意图，每行分为左侧的硬件连接图和右侧的适配器空间说明。具体内容如下：

补充假设/待确认：
- 无源器件产品收入可能未单独披露，未披露则缺失。
- 公告关键词分类为上游数据准备，不使用固定公司名单。
- 原文“弹性显著高于传统可插拔”的相对倍数不进入公式，只保留收入占比与事件计数的乘积。
- 事件计数仅覆盖个股公告，行业级事件未转化为个股公告时不进入信号。

代码：PassiveOpticalComponentContentEventExposure.py

