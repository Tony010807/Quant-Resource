SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.rating_dt AS "rating_dt",
    w.opdate AS "opdate",
    w.opmode AS "opmode",
    w.s_est_price AS "s_est_price",
    w.s_est_priceinstnum AS "s_est_priceinstnum"
FROM AShareStockRatingConsus w
WHERE w.opdate >= DATE '2020-01-01';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
