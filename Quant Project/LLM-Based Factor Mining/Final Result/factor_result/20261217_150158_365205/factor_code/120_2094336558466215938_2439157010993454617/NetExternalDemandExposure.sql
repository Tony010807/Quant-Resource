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
    w.remove_dt AS "remove_dt"
FROM AShareIndustriesClass w;

SELECT
    w.industriescode AS "industriescode",
    w.industriesname AS "industriesname"
FROM AShareIndustriesCode w;

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
