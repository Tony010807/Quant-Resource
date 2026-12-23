SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.n_info_title AS "n_info_title",
    w.n_info_ftxt AS "n_info_ftxt",
    w.n_info_fcode AS "n_info_fcode"
FROM AShareAnnInf w
WHERE w.ann_dt >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_val_mv AS "s_val_mv"
FROM AShareEODDerivativeIndicator w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
