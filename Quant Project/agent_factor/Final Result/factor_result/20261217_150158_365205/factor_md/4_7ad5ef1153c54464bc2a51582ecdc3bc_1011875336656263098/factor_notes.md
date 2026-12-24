# 因子提取结果

投资逻辑研究假设及配套 SQL、Python 代码。

代码已通过生成校验，实际计算和回测在后续阶段执行。

来源研报：4_7ad5ef1153c54464bc2a51582ecdc3bc_1011875336656263098.md
状态：failed

未完成阶段：generate_python；ValueError: {"stage": "code", "error": "总股本仅保留 cur_sign 标记为“当前”的记录，丢失历史股本变动版本，导致观察日无法按变动日回填历史总股本、市值和因子；应保留所有 is_valid 有效历史记录并按 change_dt 向前取最新。；财务、分业务收入和总股本的可得日取与 ann_dt/correct 的较晚者，和声明的 actual_ann_dt、s_stm_actual_issuingdate、change_dt 生效日不一致，会延迟已知数据；应按声明日期生效，仅在声明日期缺失时回退。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["总股本仅保留 cur_sign 标记为“当前”的记录，丢失历史股本变动版本，导致观察日无法按变动日回填历史总股本、市值和因子；应保留所有 is_valid 有效历史记录并按 change_dt 向前取最新。", "财务、分业务收入和总股本的可得日取与 ann_dt/correct 的较晚者，和声明的 actual_ann_dt、s_stm_actual_issuingdate、change_dt 生效日不一致，会延迟已知数据；应按声明日期生效，仅在声明日期缺失时回退。"], "warnings": [], "mapping": []}}}
未完成阶段：generate_python；ValueError: {"stage": "code", "error": "航运业务收入公告日对齐错误：代码优先使用 s_stm_actual_issuingdate 并对每个报告期取最早公告日，若 AShareSalesSegment 中为更正后数据，会在更正公告前使用该数据，造成未来数据。应按实际可得版本使用更正日/最晚公告日，或对多版本分别对齐。；TTM归母净利润公告日对齐存在未来数据风险：AShareTTMAndMRQ 无公告日，代码用利润表首次公告日作为 TTM 值可用日，但 TTM 值可能来自后续修订。应在该报告期实际可得日（如最晚公告日）才使用该 TTM 值，或使用带版本/公告日的数据源。；航运业务收入识别关键词过窄：仅匹配“航运、集运、油轮、干散货”，可能漏掉“集装箱运输”等航运相关业务，导致 SHIPPING_REVENUE 缺失。应结合 s_segment_itemcode 或补充“集装箱”“运输”等关键词，按定义识别航运业务收入。；现金分红 TTM 对无分红记录填 0 可能将数据缺失误判为 0 分红。定义要求窗口或公告数据不足时保留缺失；应区分“无分红”与“无记录”，无有效分红记录时保留 NaN。", "evaluation": {"static_warnings": [], "attempts": 3, "review": {"errors": ["航运业务收入公告日对齐错误：代码优先使用 s_stm_actual_issuingdate 并对每个报告期取最早公告日，若 AShareSalesSegment 中为更正后数据，会在更正公告前使用该数据，造成未来数据。应按实际可得版本使用更正日/最晚公告日，或对多版本分别对齐。", "TTM归母净利润公告日对齐存在未来数据风险：AShareTTMAndMRQ 无公告日，代码用利润表首次公告日作为 TTM 值可用日，但 TTM 值可能来自后续修订。应在该报告期实际可得日（如最晚公告日）才使用该 TTM 值，或使用带版本/公告日的数据源。", "航运业务收入识别关键词过窄：仅匹配“航运、集运、油轮、干散货”，可能漏掉“集装箱运输”等航运相关业务，导致 SHIPPING_REVENUE 缺失。应结合 s_segment_itemcode 或补充“集装箱”“运输”等关键词，按定义识别航运业务收入。", "现金分红 TTM 对无分红记录填 0 可能将数据缺失误判为 0 分红。定义要求窗口或公告数据不足时保留缺失；应区分“无分红”与“无记录”，无有效分红记录时保留 NaN。"], "warnings": [], "mapping": []}}}
本次没有成功提取到此研报的因子。

