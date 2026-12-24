SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.s_est_flstitle_inst AS "s_est_flstitle_inst",
    w.s_est_flsabstract_inst AS "s_est_flsabstract_inst",
    w.object_id AS "object_id"
FROM AShareCompanyfilings w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.ann_dt AS "ann_dt",
    w.n_info_title AS "n_info_title",
    w.n_info_ftxt AS "n_info_ftxt",
    w.n_info_fcode AS "n_info_fcode",
    w.object_id AS "object_id"
FROM AShareAnnInf w
WHERE w.ann_dt >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.s_info_listdate AS "s_info_listdate",
    w.s_info_delistdate AS "s_info_delistdate",
    w.s_info_name AS "s_info_name"
FROM AShareDescription w;

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
