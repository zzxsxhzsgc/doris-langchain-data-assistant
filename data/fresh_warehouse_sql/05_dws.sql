set hive.execution.engine=mr;   -- 开发机 Spark 起不来，DML 统一 MR（SQL 与引擎无关），可随时删

-- ============================================================================
-- 04_2_DWS.sql：由 04_SQL_剩余DWD_DWS_ADS.sql 拆分（DWS 层 9 张）
-- 调度执行：hive -f 04_2_DWS.sql --hivevar dt=2026-12-01
-- ============================================================================
-- ============================================================================
-- 二、DWS 层（9 张）
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. dws_trade_user_sku_order_1d  用户-SKU 1日下单汇总
-- 粒度：用户 + SKU + 日
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_trade_user_sku_order_1d PARTITION (dt = '${dt}')
SELECT
    user_id,
    sku_id,
    MAX(sku_name)                       AS sku_name,
    MAX(category1_id)                   AS category1_id,
    COUNT(DISTINCT order_id)            AS order_count_1d,
    SUM(sku_num)                        AS order_num_1d,
    CAST(SUM(split_total_amount) AS DECIMAL(16,2)) AS order_amount_1d
FROM fresh_dwd.dwd_trade_order_detail_inc
WHERE dt = '${dt}'
GROUP BY user_id, sku_id;


-- ----------------------------------------------------------------------------
-- 2. dws_trade_user_order_1d  用户 1日下单汇总
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_trade_user_order_1d PARTITION (dt = '${dt}')
SELECT
    o.user_id,
    o.order_count_1d,
    o.order_num_1d,
    o.order_amount_1d,
    o.order_cancel_count_1d,
    NVL(r.order_refund_count_1d, 0) AS order_refund_count_1d
FROM (
    SELECT
        user_id,
        COUNT(DISTINCT order_id)                     AS order_count_1d,
        SUM(sku_num)                                 AS order_num_1d,
        CAST(SUM(split_total_amount) AS DECIMAL(16,2)) AS order_amount_1d,
        COUNT(DISTINCT IF(order_status = '1005', order_id, NULL)) AS order_cancel_count_1d
    FROM fresh_dwd.dwd_trade_order_detail_inc
    WHERE dt = '${dt}'
    GROUP BY user_id
) o
LEFT JOIN (
    SELECT user_id, COUNT(DISTINCT order_id) AS order_refund_count_1d
    FROM fresh_dwd.dwd_trade_refund_inc
    WHERE dt = '${dt}'
    GROUP BY user_id
) r ON o.user_id = r.user_id;


-- ----------------------------------------------------------------------------
-- 3. dws_trade_user_payment_1d  用户 1日支付汇总
-- 关键点：净金额 = 支付 - 退款，是 ADS 层净 GMV 的唯一来源
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_trade_user_payment_1d PARTITION (dt = '${dt}')
SELECT
    p.user_id,
    p.payment_count_1d,
    p.payment_num_1d,
    p.payment_amount_1d,
    NVL(r.refund_amount_1d, 0) AS refund_amount_1d,
    CAST(p.payment_amount_1d - NVL(r.refund_amount_1d, 0) AS DECIMAL(16,2)) AS net_amount_1d
FROM (
    SELECT
        user_id,
        COUNT(DISTINCT order_id)                    AS payment_count_1d,
        SUM(sku_num)                                AS payment_num_1d,
        CAST(SUM(pay_amount) AS DECIMAL(16,2))      AS payment_amount_1d
    FROM fresh_dwd.dwd_trade_pay_detail_suc_inc
    WHERE dt = '${dt}'
    GROUP BY user_id
) p
LEFT JOIN (
    SELECT
        user_id,
        CAST(SUM(refund_amount) AS DECIMAL(16,2)) AS refund_amount_1d
    FROM fresh_dwd.dwd_trade_refund_inc
    WHERE dt = '${dt}' AND refund_status = '0705'
    GROUP BY user_id
) r ON p.user_id = r.user_id;


-- ----------------------------------------------------------------------------
-- 4. dws_traffic_session_page_view_1d  会话 1日浏览汇总
-- ----------------------------------------------------------------------------
-- 关键点：会话切分用 30 分钟无操作算新会话，这是经典窗口函数题
--   第一步：lag 取上一次访问时间
--   第二步：间隔 > 30 分钟标记为新会话起点
--   第三步：累加标记得到 session_seq，拼成 session_id
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_traffic_session_page_view_1d PARTITION (dt = '${dt}')
SELECT
    CONCAT(mid, '_', CAST(session_seq AS STRING)) AS session_id,
    mid,
    MAX(user_id)            AS user_id,
    MAX(is_new)             AS is_new,
    MAX(channel)            AS channel,
    COUNT(1)                AS page_view_count,
    SUM(during_time)        AS during_time_sum,
    FROM_UNIXTIME(MIN(ts) DIV 1000) AS session_start
FROM (
    SELECT
        *,
        SUM(is_new_session) OVER (PARTITION BY mid ORDER BY ts) AS session_seq
    FROM (
        SELECT
            *,
            CASE
                WHEN last_ts IS NULL OR (ts - last_ts) > 1800000 THEN 1
                ELSE 0
            END AS is_new_session
        FROM (
            SELECT
                *,
                LAG(ts) OVER (PARTITION BY mid ORDER BY ts) AS last_ts
            FROM fresh_dwd.dwd_traffic_page_view_inc
            WHERE dt = '${dt}'
        ) a
    ) b
) c
GROUP BY mid, session_seq;


-- ----------------------------------------------------------------------------
-- 5. dws_fulfill_warehouse_1d  仓 1日履约汇总（生鲜特色）
-- 关键点：P90 用 percentile_approx，不用平均值
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_fulfill_warehouse_1d PARTITION (dt = '${dt}')
SELECT
    warehouse_id,
    MAX(warehouse_name) AS warehouse_name,
    MAX(city_id)        AS city_id,
    COUNT(DISTINCT order_id)  AS order_count_1d,
    COUNT(DISTINCT order_id)  AS sign_count_1d,
    CAST(AVG(pick_duration_min) AS DECIMAL(10,2))    AS avg_pick_duration_1d,
    CAST(AVG(deliver_duration_min) AS DECIMAL(10,2)) AS avg_deliver_duration_1d,
    CAST(AVG(total_duration_min) AS DECIMAL(10,2))   AS avg_total_duration_1d,
    CAST(PERCENTILE_APPROX(total_duration_min, 0.9) AS DECIMAL(10,2)) AS p90_total_duration_1d,
    SUM(IF(is_timeout = '1', 1, 0)) AS timeout_count_1d,
    CAST(SUM(IF(is_timeout = '1', 1, 0)) / COUNT(1) AS DECIMAL(10,4)) AS timeout_rate_1d
FROM fresh_dwd.dwd_fulfill_delivery_inc
WHERE dt = '${dt}'
GROUP BY warehouse_id;


-- ----------------------------------------------------------------------------
-- 6. dws_inventory_sku_warehouse_1d  仓-SKU 1日库存汇总
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_inventory_sku_warehouse_1d PARTITION (dt = '${dt}')
SELECT
    warehouse_id,
    sku_id,
    MAX(category1_id)      AS category1_id,
    MAX(temperature_layer) AS temperature_layer,
    MAX(begin_stock_qty)   AS begin_stock_qty,
    MAX(end_stock_qty)     AS end_stock_qty,
    MAX(in_qty)            AS in_qty,
    MAX(out_qty)           AS out_qty,
    MAX(stock_amount)      AS stock_amount,
    CAST((MAX(begin_stock_qty) + MAX(end_stock_qty)) / 2 AS DECIMAL(16,2)) AS avg_stock_amount,
    MAX(is_sold_out)       AS is_sold_out,
    MAX(is_out_of_stock)   AS is_out_of_stock
FROM fresh_dwd.dwd_inventory_sku_1d
WHERE dt = '${dt}'
GROUP BY warehouse_id, sku_id;


-- ----------------------------------------------------------------------------
-- 7. dws_trade_user_sku_order_nd  用户-SKU 近 n 日下单汇总
-- 关键点：用 1 日表滚动聚合，不重复扫明细，这是分层省算力的体现
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_trade_user_sku_order_nd PARTITION (dt = '${dt}')
SELECT
    user_id,
    sku_id,
    MAX(sku_name) AS sku_name,
    SUM(IF(dt >= DATE_SUB('${dt}', 6), order_count_1d, 0))  AS order_count_7d,
    SUM(IF(dt >= DATE_SUB('${dt}', 6), order_num_1d, 0))    AS order_num_7d,
    CAST(SUM(IF(dt >= DATE_SUB('${dt}', 6), order_amount_1d, 0)) AS DECIMAL(16,2)) AS order_amount_7d,
    SUM(order_count_1d)                                     AS order_count_30d,
    SUM(order_num_1d)                                       AS order_num_30d,
    CAST(SUM(order_amount_1d) AS DECIMAL(16,2))             AS order_amount_30d
FROM fresh_dws.dws_trade_user_sku_order_1d
WHERE dt >= DATE_SUB('${dt}', 29) AND dt <= '${dt}'
GROUP BY user_id, sku_id;


-- ----------------------------------------------------------------------------
-- 8. dws_trade_user_order_td  用户历史累计下单
-- 关键点：昨天累计 + 今天增量，合并去重，这是"累计表"的标准写法
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_trade_user_order_td PARTITION (dt = '${dt}')
SELECT
    user_id,
    MIN(order_date_first) AS order_date_first,
    MAX(order_date_last)  AS order_date_last,
    SUM(order_count_td)   AS order_count_td,
    CAST(SUM(order_amount_td) AS DECIMAL(16,2)) AS order_amount_td
FROM (
    SELECT user_id, order_date_first, order_date_last, order_count_td, order_amount_td
    FROM fresh_dws.dws_trade_user_order_td
    WHERE dt = DATE_SUB('${dt}', 1)

    UNION ALL

    SELECT
        user_id,
        '${dt}' AS order_date_first,
        '${dt}' AS order_date_last,
        order_count_1d AS order_count_td,
        order_amount_1d AS order_amount_td
    FROM fresh_dws.dws_trade_user_order_1d
    WHERE dt = '${dt}'
) t
GROUP BY user_id;


-- ----------------------------------------------------------------------------
-- 9. dws_user_login_td  用户历史累计登录
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dws.dws_user_login_td PARTITION (dt = '${dt}')
SELECT
    user_id,
    MIN(login_date_first) AS login_date_first,
    MAX(login_date_last)  AS login_date_last,
    SUM(login_count_td)   AS login_count_td
FROM (
    SELECT user_id, login_date_first, login_date_last, login_count_td
    FROM fresh_dws.dws_user_login_td
    WHERE dt = DATE_SUB('${dt}', 1)

    UNION ALL

    SELECT
        user_id,
        '${dt}' AS login_date_first,
        '${dt}' AS login_date_last,
        COUNT(1) AS login_count_td
    FROM fresh_dwd.dwd_user_login_inc
    WHERE dt = '${dt}'
    GROUP BY user_id
) t
GROUP BY user_id;


