SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.s_segment_item AS "s_segment_item",
    w.s_segment_itemcode AS "s_segment_itemcode",
    w.s_segment_sales AS "s_segment_sales",
    w.opdate AS "opdate",
    w.crncy_code AS "crncy_code"
FROM AShareSalesSegment w
WHERE w.opdate >= DATE '2020-01-01';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.trade_dt AS "trade_dt",
    w.s_dq_adjclose AS "s_dq_adjclose"
FROM AShareEODPrices w
WHERE w.trade_dt >= '20200101';

SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.wind_sec_code AS "wind_sec_code",
    w.wind_sec_name AS "wind_sec_name",
    w.entry_dt AS "entry_dt",
    w.remove_dt AS "remove_dt",
    w.cur_sign AS "cur_sign"
FROM AShareConseption w
WHERE w.entry_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
