SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.s_est_flstitle_inst AS "s_est_flstitle_inst"
FROM AShareCompanyfilings w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.s_event_anncedate AS "s_event_anncedate",
    w.s_event_categorycode AS "s_event_categorycode"
FROM AShareMajorEvent w
WHERE w.s_event_anncedate >= '20200101';

SELECT
    w.s_typcode AS "s_typcode",
    w.s_typname AS "s_typname"
FROM AShareTypeCode w;

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
