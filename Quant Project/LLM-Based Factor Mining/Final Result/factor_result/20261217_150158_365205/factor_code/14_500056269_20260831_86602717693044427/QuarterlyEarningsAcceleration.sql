SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.opdate AS "opdate",
    w.s_qfa_deductedprofit AS "s_qfa_deductedprofit",
    w.s_fa_deductedprofit AS "s_fa_deductedprofit"
FROM AShareFinancialIndicator w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close",
    w.s_dq_preclose AS "s_dq_preclose"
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
