SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.n_info_title AS "n_info_title",
    w.n_info_ftxt AS "n_info_ftxt"
FROM AShareAnnInf w
WHERE w.ann_dt >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.s_est_flstitle_inst AS "s_est_flstitle_inst",
    w.s_est_flsabstract_inst AS "s_est_flsabstract_inst"
FROM AShareCompanyfilings w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.s_event_categorycode AS "s_event_categorycode",
    w.s_event_content AS "s_event_content",
    w.s_event_anncedate AS "s_event_anncedate",
    w.s_event_hapdate AS "s_event_hapdate"
FROM AShareMajorEvent w
WHERE w.s_event_anncedate >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
