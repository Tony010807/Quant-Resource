SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.net_profit_parent_comp_ttm AS "net_profit_parent_comp_ttm",
    w.s_val_mv AS "s_val_mv"
FROM AShareEODDerivativeIndicator w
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
