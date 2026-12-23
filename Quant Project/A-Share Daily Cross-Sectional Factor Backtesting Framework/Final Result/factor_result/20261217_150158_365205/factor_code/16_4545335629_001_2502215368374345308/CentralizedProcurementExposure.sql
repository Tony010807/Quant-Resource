SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.s_event_categorycode AS "s_event_categorycode",
    w.s_event_content AS "s_event_content",
    w.s_event_hapdate AS "s_event_hapdate",
    w.s_event_anncedate AS "s_event_anncedate"
FROM AShareMajorEvent w
WHERE w.s_event_anncedate >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.n_info_title AS "n_info_title",
    w.n_info_fcode AS "n_info_fcode",
    w.n_info_ftxt AS "n_info_ftxt"
FROM AShareAnnInf w
WHERE w.ann_dt >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.s_est_flstitle_inst AS "s_est_flstitle_inst",
    w.s_est_flsabstract_inst AS "s_est_flsabstract_inst"
FROM AShareCompanyfilings w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_val_mv AS "s_val_mv"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_sales AS "s_segment_sales",
    w.opdate AS "opdate"
FROM AShareSalesSegment w
WHERE w.report_period >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.oper_rev AS "oper_rev",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type",
    w.opdate AS "opdate"
FROM AShareIncome w
WHERE w.ann_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
