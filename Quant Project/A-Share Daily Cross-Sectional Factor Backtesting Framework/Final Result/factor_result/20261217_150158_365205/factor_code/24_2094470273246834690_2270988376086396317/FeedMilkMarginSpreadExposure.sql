SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose",
    w.s_dq_adjpreclose AS "s_dq_adjpreclose",
    w.s_dq_tradestatus AS "s_dq_tradestatus"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_itemcode AS "s_segment_itemcode",
    w.s_segment_sales AS "s_segment_sales",
    w.opdate AS "opdate"
FROM AShareSalesSegment w
WHERE w.report_period >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type",
    w.opdate AS "opdate",
    w.oper_rev AS "oper_rev",
    w.less_oper_cost AS "less_oper_cost"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate"
FROM AShareIssuingDatePredict w
WHERE w.s_stm_actual_issuingdate >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
