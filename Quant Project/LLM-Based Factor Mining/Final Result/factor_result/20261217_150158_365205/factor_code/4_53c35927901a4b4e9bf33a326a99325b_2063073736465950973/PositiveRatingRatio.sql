SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.s_est_estnewtime_inst AS "s_est_estnewtime_inst",
    w.s_est_institute AS "s_est_institute",
    w.s_est_rating_inst AS "s_est_rating_inst",
    w.opdate AS "opdate"
FROM AShareStockRating w
WHERE w.s_est_estnewtime_inst >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
