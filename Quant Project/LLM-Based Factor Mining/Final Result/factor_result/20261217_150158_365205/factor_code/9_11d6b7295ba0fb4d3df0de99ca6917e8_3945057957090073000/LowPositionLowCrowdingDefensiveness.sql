SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_date AS "ann_date",
    w.report_period AS "report_period",
    w.s_holder_holdercategory AS "s_holder_holdercategory",
    w.s_holder_pct AS "s_holder_pct"
FROM AShareinstHolderDerData w
WHERE w.ann_date >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
