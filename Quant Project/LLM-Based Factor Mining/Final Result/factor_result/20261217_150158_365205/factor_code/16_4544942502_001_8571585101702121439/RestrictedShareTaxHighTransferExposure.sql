SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.s_info_listdate AS "s_info_listdate",
    w.s_share_lst AS "s_share_lst"
FROM AShareFreeFloatCalendar w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.s_div_prelandate AS "s_div_prelandate",
    w.s_div_preanndt AS "s_div_preanndt",
    w.ann_dt AS "ann_dt",
    w.report_period AS "report_period",
    w.stk_dvd_per_sh AS "stk_dvd_per_sh",
    w.s_div_bonusrate AS "s_div_bonusrate",
    w.s_div_conversedrate AS "s_div_conversedrate",
    w.s_div_progress AS "s_div_progress",
    w.is_changed AS "is_changed"
FROM AShareDividend w
WHERE w.s_div_prelandate >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.tot_shr_today AS "tot_shr_today"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
