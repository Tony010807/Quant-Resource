SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.n_info_title AS "n_info_title",
    w.n_info_ftxt AS "n_info_ftxt"
FROM AShareAnnInf w
WHERE w.ann_dt >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.wind_sec_code AS "wind_sec_code",
    w.wind_sec_name AS "wind_sec_name",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt"
FROM AShareConseption w;

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
