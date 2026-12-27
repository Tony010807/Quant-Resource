SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_sales AS "s_segment_sales"
FROM AShareSalesSegment w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate"
FROM AShareIssuingDatePredict w
WHERE w.s_stm_actual_issuingdate >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.tot_oper_rev AS "tot_oper_rev",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
