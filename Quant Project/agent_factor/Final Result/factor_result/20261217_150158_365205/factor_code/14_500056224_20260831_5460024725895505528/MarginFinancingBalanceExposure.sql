SELECT
    w.s_info_windcode AS "s_info_windcode",
    w.report_period AS "report_period",
    w.ann_dt AS "ann_dt",
    w.statement_type AS "statement_type",
    w.lending_funds AS "lending_funds",
    w.tot_assets AS "tot_assets"
FROM AShareBalanceSheet w
WHERE w.ann_dt >= '20200101';

SELECT
    w.s_marsum_exchmarket AS "s_marsum_exchmarket",
    w.trade_dt AS "trade_dt",
    w.s_marsum_margintradebalance AS "s_marsum_margintradebalance"
FROM AShareMarginTradeSum w
WHERE w.trade_dt >= '20200101';

SELECT
    w.trade_days AS "trade_days"
FROM AShareCalendar w
WHERE w.trade_days >= '20200101'
