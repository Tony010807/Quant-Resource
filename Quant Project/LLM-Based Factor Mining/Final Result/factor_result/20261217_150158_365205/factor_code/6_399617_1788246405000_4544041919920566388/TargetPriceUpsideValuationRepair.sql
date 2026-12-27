SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_close AS "s_dq_close"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.rating_dt AS "rating_dt",
    w.s_est_price AS "s_est_price"
FROM AShareStockRatingConsus w
WHERE w.rating_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
