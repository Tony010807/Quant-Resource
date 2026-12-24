SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_pctchange AS "s_dq_pctchange"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.sw_ind_code AS "sw_ind_code",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt",
    w.cur_sign AS "cur_sign"
FROM AShareSWIndustriesClass w;

SELECT
    w.industriescode AS "industriescode",
    w.industriesname AS "industriesname",
    w.levelnum AS "levelnum",
    w.used AS "used"
FROM AShareIndustriesCode w;

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
