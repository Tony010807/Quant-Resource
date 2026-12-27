SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.n_info_title AS "n_info_title",
    w.n_info_ftxt AS "n_info_ftxt"
FROM AShareAnnInf w
WHERE w.ann_dt >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.crncy_code AS "crncy_code",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_itemcode AS "s_segment_itemcode",
    w.s_segment_sales AS "s_segment_sales"
FROM AShareSalesSegment w
WHERE w.report_period >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type",
    w.crncy_code AS "crncy_code",
    w.oper_rev AS "oper_rev",
    w.tot_oper_rev AS "tot_oper_rev"
FROM AShareIncome w
WHERE w.actual_ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
