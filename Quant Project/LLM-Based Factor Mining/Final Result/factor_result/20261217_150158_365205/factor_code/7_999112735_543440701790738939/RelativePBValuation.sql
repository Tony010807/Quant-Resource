SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_val_pb_new AS "s_val_pb_new"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.opdate AS "opdate",
    w.s_fa_roe AS "s_fa_roe"
FROM AShareFinancialIndicator w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.sw_ind_code AS "sw_ind_code",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt",
    w.cur_sign AS "cur_sign"
FROM AShareSWIndustriesClass w
WHERE w.entry_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
