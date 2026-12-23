SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.sw_ind_code AS "sw_ind_code",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt",
    w.cur_sign AS "cur_sign"
FROM AShareSWIndustriesClass w;

SELECT
    w.industriescode AS "industriescode",
    w.industriesname AS "industriesname"
FROM AShareIndustriesCode w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_cost AS "s_segment_cost",
    w.opdate AS "opdate"
FROM AShareSalesSegment w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.statement_type AS "statement_type",
    w.tot_oper_cost AS "tot_oper_cost",
    w.opdate AS "opdate"
FROM AShareIncome w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
