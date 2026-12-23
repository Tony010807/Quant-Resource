SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_itemcode AS "s_segment_itemcode",
    w.s_segment_sales AS "s_segment_sales",
    w.crncy_code AS "crncy_code",
    w.opdate AS "opdate"
FROM AShareSalesSegment w;

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_stm_actual_issuingdate AS "s_stm_actual_issuingdate",
    w.s_stm_predict_issuingdate AS "s_stm_predict_issuingdate",
    w.s_stm_correct_issuingdate AS "s_stm_correct_issuingdate",
    w.s_stm_correct_num AS "s_stm_correct_num",
    w.ann_dt AS "ann_dt",
    w.opdate AS "opdate"
FROM AShareIssuingDatePredict w
WHERE w.s_stm_actual_issuingdate >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.actual_ann_dt AS "actual_ann_dt",
    w.statement_type AS "statement_type",
    w.tot_oper_rev AS "tot_oper_rev",
    w.crncy_code AS "crncy_code",
    w.opdate AS "opdate"
FROM AShareIncome w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.wind_ind_code AS "wind_ind_code",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt",
    w.cur_sign AS "cur_sign"
FROM AShareIndustriesClass w;

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
