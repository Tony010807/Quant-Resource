# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：24_2094470327114280961_6146377617982663553.md
状态：partial

未完成阶段：generate_python；ValueError: {"stage": "static", "error": "第 245 行 merge_asof 右表需要按 'avail_date' 全局升序。请在参数中显式使用 .sort_values('avail_date', kind='stable')，证券、报告期等分组列不能排在时间键之前。"}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "财务指标表按报告期去重时只保留了最新公告版本，导致在原始公告日与后续修订公告日之间使用修订值或丢失原始值，存在未来数据回填。应保留所有公告版本，并按观察日通过公告日对齐选取当日已公告的最新版本。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["财务指标表按报告期去重时只保留了最新公告版本，导致在原始公告日与后续修订公告日之间使用修订值或丢失原始值，存在未来数据回填。应保留所有公告版本，并按观察日通过公告日对齐选取当日已公告的最新版本。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "输出被无条件限制为 2020-01-01 起，因子定义未规定该起始日期，会丢弃更早日期并改变日频覆盖；应移除该固定日期过滤，仅按有效数据和算子窗口输出。；直接使用 value_diff_institute_act 和 s_dq_amount 相除，未按 Wind 原始金额单位与定义要求的“元”统一换算（资金流通常为万元、成交额通常为千元），会使净流入强度量纲和数值错误；应先换算为元再计算比例。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["输出被无条件限制为 2020-01-01 起，因子定义未规定该起始日期，会丢弃更早日期并改变日频覆盖；应移除该固定日期过滤，仅按有效数据和算子窗口输出。", "直接使用 value_diff_institute_act 和 s_dq_amount 相除，未按 Wind 原始金额单位与定义要求的“元”统一换算（资金流通常为万元、成交额通常为千元），会使净流入强度量纲和数值错误；应先换算为元再计算比例。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "输出日期被硬编码为 2020-01-01 起（out_cal 和最终 result 均过滤），会无条件丢弃此前所有有效交易日的因子值；最终定义未指定该起始日期，应移除该限制，按数据可用区间输出全部日频结果。；收入拆分对齐仅按 avail_date 向后取最近公告，未按报告期取最新可得；当旧报告期的更正公告晚于新报告期公告时，因子会回退到旧报告期收入拆分，违背“最新可得主营业务构成”。应在每个观察日选择 avail_date<=date 中 report_period 最大的事件，同一报告期再取最新公告版本。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["输出日期被硬编码为 2020-01-01 起（out_cal 和最终 result 均过滤），会无条件丢弃此前所有有效交易日的因子值；最终定义未指定该起始日期，应移除该限制，按数据可用区间输出全部日频结果。", "收入拆分对齐仅按 avail_date 向后取最近公告，未按报告期取最新可得；当旧报告期的更正公告晚于新报告期公告时，因子会回退到旧报告期收入拆分，违背“最新可得主营业务构成”。应在每个观察日选择 avail_date<=date 中 report_period 最大的事件，同一报告期再取最新公告版本。"], "warnings": [], "mapping": []}}}
跳过因子：AISupplyChainInfrastructureRotation；ReviewBlocked: 收入拆分未实现：AShareSalesSegment 中的 s_segment_sales 未被按业务项归类汇总，且缺少总营业收入字段及业务项到两类 AI 环节的映射，无法得到 DATA_CENTER_INFRA_REVENUE_SHARE 和 AI_COMPUTE_MATERIALS_REVENUE_SHARE；需补充总营业收入和映射依据，不能将两类占比固定为缺失导致因子全为 NaN。

## Wind 取数：DeRatingValuationPEGPressure
- SQL：DeRatingValuationPEGPressure.sql
- AShareEODDerivativeIndicator：s_info_windcode、trade_dt、s_val_pe
- AShareFinancialIndicator：s_info_windcode、report_period、ann_dt、opdate、s_fa_yoynetprofit
- AShareCalendar：trade_days
## DeRatingValuationPEGPressure
来源研报：24_2094470327114280961_6146377617982663553.md
类型：逻辑构造
原文调查显示全年价格回报预期低于全A盈利增速，隐含杀估值；高估值和长久期资产在估值收缩中更脆弱，盈利兑现和低估值方向相对占优。日频上，用PE除以净利润同比增速构建PEG，反向排名衡量估值相对盈利增长的压力。PEG越高，估值收缩时越脆弱；PEG越低，相对占优。个股差异来自估值和盈利增长。
公式：`-RANK(PE_RATIO / EARNINGS_GROWTH_YOY)`

公式输入变量：
- PE_RATIO：个股日频市盈率，单位倍，按观察日收盘价和最新可得盈利计算；小于等于0视为无效。
- EARNINGS_GROWTH_YOY：个股最新公告期净利润同比增长率，单位小数，按观察日已公告版本对齐；小于等于0不参与PEG计算。

算子定义：
- RANK：每个交易日横截面百分位排名，取值0到1，值越大排名越高；并列取平均名次；PE_RATIO小于等于0、EARNINGS_GROWTH_YOY小于等于0或输入缺失的股票不参与当日排名并输出缺失。

研究对象：具备日频PE和最新可得净利润同比正增长的股票
期间：日频输出；PE为当日，净利润同比为最近可得公告期；窗口不足或增长非正保留缺失。
比较口径：横截面比较PEG反向排名；因子值越高表示PEG越低，在隐含杀估值环境中相对占优。
定义指纹：67d0861a14f3c91bff6f7ad014bc79d7cde4b212fa0f06b5fab0bb06955d130b

通过方案 1
- 不限定原文调查样本、年度窗口和5%-10%/10%-15%具体区间，把“隐含杀估值”迁移为日频估值与盈利预期差；用个股估值分位、盈利收益率和盈利预期修正代理估值压力，以高估值/长久期暴露构造截面差异。
- 保留条件：必须保留盈利增长与估值变化之间的抵消关系。
- 保留条件：必须保留高估值/长久期资产更脆弱的条件。
- 保留条件：需要日频价格更新或盈利预期数据来形成可更新信号。
- 解除限制：解除调查样本、年度频率和具体收益率/盈利增速区间限制，因为这些不改变估值收缩机制。
- 解除限制：解除仅限上证指数和全A范围限制，可迁移到有个股估值和盈利预期数据的市场。

原文依据：
- Markdown 原文第 672 行到第 672 行：## （四）预期收益：全年收益率预期维持至 5%-10%，盈利增速预期为 10%-15% 
- Markdown 原文第 676 行到第 676 行：，隐含杀估值预期 。 为 10%-15% 全年预期收益率预期主要维持至 5%-10%

补充假设/待确认：
- 用PEG刻画高估值/长久期资产在杀估值环境中的脆弱性，是原文未给出的研究约定。
- 仅对正增长公司计算PEG，负增长或亏损公司保留缺失，避免扭曲排名。
- 市场级隐含杀估值没有直接日频观测，因子通过个股估值与盈利增长截面暴露实现。

代码：DeRatingValuationPEGPressure.py


## Wind 取数：HighRotationMomentumReversal
- SQL：HighRotationMomentumReversal.sql
- AShareEODPrices：s_info_windcode、trade_dt、s_dq_pctchange、s_dq_tradestatus
- AShareIndustriesClass：s_info_windcode、wind_ind_code、entry_dt、remove_dt
- AShareCalendar：trade_days
## HighRotationMomentumReversal
来源研报：24_2094470327114280961_6146377617982663553.md
类型：逻辑构造
原文调查显示市场主线缺失、行业轮动加快，单一主线和行业动量持续性减弱，集中押注单一主线风险上升。日频上，用行业20日动量乘以当日行业收益离散度衡量的轮动速度，并取反向。高轮动状态下，近期行业动量越强，后续反转风险越高；低动量行业相对占优。个股差异来自所属行业短期动量。
公式：`-INDUSTRY_MOMENTUM_20D(DAILY_RETURN, INDUSTRY_CODE) * ROTATION_SPEED_5D(DAILY_RETURN, INDUSTRY_CODE)`

公式输入变量：
- DAILY_RETURN：个股日频收益率，单位小数，按交易日收盘价计算；停牌日缺失。
- INDUSTRY_CODE：个股当日有效Wind行业代码，按行业归属区间对齐；用于行业动量和行业间轮动速度计算。

算子定义：
- INDUSTRY_MOMENTUM_20D：按INDUSTRY_CODE分组，先对行业内每日DAILY_RETURN取等权平均，再对行业日收益取最近20个有效交易日算术平均，min_periods=15；每只股票取所属行业值。
- ROTATION_SPEED_5D：先计算各行业最近5个交易日等权平均日收益，行业均值min_periods=4；再在当日所有有效行业间计算总体标准差，ddof=1，至少需要5个行业；同一交易日全市场股票取相同轮动速度值。

研究对象：具备日频收益率和有效行业归属的股票
期间：日频输出；行业动量20个交易日，轮动速度5个交易日；不足窗口保留缺失。
比较口径：横截面比较高轮动状态下的行业短期动量反向暴露；因子值越高表示所属行业近期动量越低，预期在高轮动环境中相对占优。
定义指纹：9f539c398f2bc62a012dda2703dfb78dffb3790b64eb2d47ebf889c8dace89ee

通过方案 1
- 不限定原文调查样本和33%/20%/17%具体比例，把“快速轮动预期”迁移为日频行业收益离散度和排名变化；在高轮动状态下，降低短期动量暴露或采用反转，以个股或行业短期动量暴露构造截面差异。
- 保留条件：必须保留轮动速度影响行业动量持续性的传导。
- 保留条件：必须保留个股或行业短期动量暴露差异。
- 保留条件：需要日频行业收益数据计算轮动状态。
- 解除限制：解除调查样本、月度频率和具体比例限制，因为这些不改变轮动速度影响动量持续性的机制。
- 解除限制：解除仅限A股行业列表限制，可迁移到有日频行业收益数据的市场。

原文依据：
- Markdown 原文第 117 行到第 117 行：）的机构 ⚫  当前市场共识相对分散，认为将步入主线缺失、快速轮动阶段（ 27%→33%投资者比例最高， ） 认为将向新能源、机器人、创新药等产业景气方向扩散（9%→20%的比例次之，而认为主线将重回 AI 算力的预期显著下降（43%→17% ）。 
- Markdown 原文第 1132 行到第 1132 行：） ⚫  当前市场共识相对分散，认为将步入主线缺失、快速轮动阶段（27%→33%的机构投资者比例最高，认为将向新能源、机器人、创新药等产业景气方向算力的预期显著下降 扩散（9%→20% ）的比例次之，而认为主线将重回 AI（43%→17% ）。 

补充假设/待确认：
- 行业收益离散度被用作轮动速度代理，可能同时受市场波动影响；未额外加入波动率控制以避免无关变量。
- 行业分类为低频归属数据，但实际驱动因子变化的是每日行业收益。
- 行业数量不足5个或历史不足时ROTATION_SPEED_5D缺失，不填充。

代码：HighRotationMomentumReversal.py

