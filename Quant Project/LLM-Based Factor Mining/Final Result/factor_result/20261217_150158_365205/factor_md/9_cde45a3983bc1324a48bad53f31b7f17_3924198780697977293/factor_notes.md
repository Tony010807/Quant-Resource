# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：9_cde45a3983bc1324a48bad53f31b7f17_3924198780697977293.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "AShareCapitalization 通过猜测 is_valid 取值（仅接受 \"1\"/\"1.0\"/\"true\"）过滤，编码含义无依据，会误删 is_valid 为空或取其它合法值的有效股本记录，导致总股本/PE 及历史分位缺失；应按确定的 is_valid 含义处理或不做该过滤，仅剔除能确认为无效的记录。；AShareTTMAndMRQ 的 statement_type 被硬编码为 \"408001000\"（或唯一含\"合并\"者）来当归母口径，属猜测编码；若实际数据的报表口径表示不同，会导致 TTM 全空、因子整体缺失；应依据数据中实际归母 TTM 口径映射选择，不要猜具体编码。；声明的 AShareIssuingDatePredict（s_stm_actual_issuingdate/s_stm_correct_issuingdate）仅被校验存在却完全未参与计算，公告可得时间与历史修订只靠 AShareTTMAndMRQ.opdate 对齐；应按实际/更正披露日做 PIT 公告对齐，否则公告时点与修订版本处理可能与基准口径不一致。；CS_RANK 是在包含停牌日（当日无有效收盘价、但 YOY 仍非空）的面板行上做横截面排名，这些无效对象占用了排名分母并使有收盘价股票的归一化取值发生偏移；应按当日有效计算对象（有有效收盘价/可计算 PE 的股票）限定 CS_RANK 的截面集合后再与 TS_PERCENTILE 合成。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["AShareCapitalization 通过猜测 is_valid 取值（仅接受 \"1\"/\"1.0\"/\"true\"）过滤，编码含义无依据，会误删 is_valid 为空或取其它合法值的有效股本记录，导致总股本/PE 及历史分位缺失；应按确定的 is_valid 含义处理或不做该过滤，仅剔除能确认为无效的记录。", "AShareTTMAndMRQ 的 statement_type 被硬编码为 \"408001000\"（或唯一含\"合并\"者）来当归母口径，属猜测编码；若实际数据的报表口径表示不同，会导致 TTM 全空、因子整体缺失；应依据数据中实际归母 TTM 口径映射选择，不要猜具体编码。", "声明的 AShareIssuingDatePredict（s_stm_actual_issuingdate/s_stm_correct_issuingdate）仅被校验存在却完全未参与计算，公告可得时间与历史修订只靠 AShareTTMAndMRQ.opdate 对齐；应按实际/更正披露日做 PIT 公告对齐，否则公告时点与修订版本处理可能与基准口径不一致。", "CS_RANK 是在包含停牌日（当日无有效收盘价、但 YOY 仍非空）的面板行上做横截面排名，这些无效对象占用了排名分母并使有收盘价股票的归一化取值发生偏移；应按当日有效计算对象（有有效收盘价/可计算 PE 的股票）限定 CS_RANK 的截面集合后再与 TS_PERCENTILE 合成。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

