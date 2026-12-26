set hive.execution.engine=mr;   -- 开发机 Spark 起不来，DML 统一 MR（SQL 与引擎无关），可随时删

-- ============================================================================
-- 04_3_ADS.sql：由 04_SQL_剩余DWD_DWS_ADS.sql 拆分（ADS 层 9 张）
-- 调度执行：hive -f 04_3_ADS.sql --hivevar dt=2026-12-01
-- ============================================================================
-- ============================================================================
-- 三、ADS 层（9 张）
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. ads_trade_gmv_dt  分仓分类目 GMV 日报
-- 口径：不含运费；按支付时间归日；退款不回冲，另给净 GMV
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_trade_gmv_dt PARTITION (dt = '${dt}')
SELECT
    p.warehouse_id,
    p.warehouse_name,
    p.city_id,
    p.category1_id,
    NVL(c.category1_name, '未知类目') AS category1_name,
    p.payment_user_count,
    p.payment_order_count,
    p.gmv_amount,
    NVL(r.refund_amount, 0)                                   AS refund_amount,
    CAST(p.gmv_amount - NVL(r.refund_amount, 0) AS DECIMAL(16,2)) AS net_gmv_amount,
    -- 客单价 = GMV / 订单数（不是 / 用户数，那是人均消费）
    CAST(p.gmv_amount / NULLIF(p.payment_order_count, 0) AS DECIMAL(16,2)) AS avg_order_amount
FROM (
    -- 先聚合到 仓+类目 粒度，再 join 退款，避免明细行把退款金额放大
    SELECT
        warehouse_id,
        MAX(warehouse_name) AS warehouse_name,
        MAX(city_id)        AS city_id,
        category1_id,
        COUNT(DISTINCT user_id)  AS payment_user_count,
        COUNT(DISTINCT order_id) AS payment_order_count,
        CAST(SUM(pay_amount) AS DECIMAL(16,2)) AS gmv_amount
    FROM fresh_dwd.dwd_trade_pay_detail_suc_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id, category1_id
) p
LEFT JOIN (
    SELECT warehouse_id, category1_id,
           CAST(SUM(refund_amount) AS DECIMAL(16,2)) AS refund_amount
    FROM fresh_dwd.dwd_trade_refund_inc
    WHERE dt = '${dt}' AND refund_status = '0705'
    GROUP BY warehouse_id, category1_id
) r ON p.warehouse_id = r.warehouse_id AND p.category1_id = r.category1_id
LEFT JOIN (
    SELECT category1_id, MAX(category1_name) AS category1_name
    FROM fresh_dim.dim_item_category WHERE dt = '${dt}' GROUP BY category1_id
) c ON p.category1_id = c.category1_id;


-- ----------------------------------------------------------------------------
-- 2. ads_fulfill_timeliness_dt  履约时效日报
-- 关键点：同时给平均值和 P50/P90，业务看 P90
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_fulfill_timeliness_dt PARTITION (dt = '${dt}')
SELECT
    warehouse_id,
    MAX(warehouse_name) AS warehouse_name,
    MAX(city_id)        AS city_id,
    COUNT(DISTINCT order_id) AS sign_order_count,
    CAST(AVG(total_duration_min) AS DECIMAL(10,2)) AS avg_total_duration,
    CAST(PERCENTILE_APPROX(total_duration_min, 0.5) AS DECIMAL(10,2)) AS p50_total_duration,
    CAST(PERCENTILE_APPROX(total_duration_min, 0.9) AS DECIMAL(10,2)) AS p90_total_duration,
    SUM(IF(is_timeout = '1', 1, 0)) AS timeout_order_count,
    CAST(SUM(IF(is_timeout = '1', 1, 0)) / COUNT(1) AS DECIMAL(10,4)) AS timeout_rate,
    CAST(1 - SUM(IF(is_timeout = '1', 1, 0)) / COUNT(1) AS DECIMAL(10,4)) AS on_time_rate
FROM fresh_dwd.dwd_fulfill_delivery_inc
WHERE dt = '${dt}'
GROUP BY warehouse_id;


-- ----------------------------------------------------------------------------
-- 3. ads_inventory_turnover_dt  库存周转与售罄日报
-- 口径：
--   售罄率 = 当日售罄 SKU 数 / 当日有销量 SKU 数
--   缺货率 = 期末库存低于安全库存的 SKU 数 / 在售 SKU 数
--   周转天数 = 平均库存金额 / 当日出库金额（日粒度，直接相除）
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_inventory_turnover_dt PARTITION (dt = '${dt}')
SELECT
    i.warehouse_id,
    i.warehouse_name,
    i.category1_id,
    NVL(c.category1_name, '未知类目') AS category1_name,
    i.sku_count,
    i.sold_out_sku_count,
    i.out_of_stock_sku_count,
    CAST(i.sold_out_sku_count / NULLIF(i.sale_sku_count, 0) AS DECIMAL(10,4))   AS sold_out_rate,
    CAST(i.out_of_stock_sku_count / NULLIF(i.sku_count, 0) AS DECIMAL(10,4))    AS out_of_stock_rate,
    i.avg_stock_amount,
    CAST(NVL(o.out_amount, 0) AS DECIMAL(16,2)) AS out_amount,
    CAST(i.avg_stock_amount / NULLIF(o.out_amount, 0) AS DECIMAL(10,2))         AS turnover_days
FROM (
    -- 先聚合到 仓+类目 粒度
    SELECT
        i.warehouse_id,
        MAX(w.warehouse_name) AS warehouse_name,
        i.category1_id,
        COUNT(DISTINCT i.sku_id) AS sku_count,
        COUNT(DISTINCT IF(i.out_qty > 0, i.sku_id, NULL))     AS sale_sku_count,
        COUNT(DISTINCT IF(i.is_sold_out = '1', i.sku_id, NULL))     AS sold_out_sku_count,
        COUNT(DISTINCT IF(i.is_out_of_stock = '1', i.sku_id, NULL)) AS out_of_stock_sku_count,
        CAST(SUM(NVL(i.begin_stock_qty, 0) + NVL(i.end_stock_qty, 0)) / 2 AS DECIMAL(16,2)) AS avg_stock_amount
    FROM fresh_dwd.dwd_inventory_sku_1d i
    LEFT JOIN (
        SELECT warehouse_id, warehouse_name FROM fresh_dim.dim_wms_warehouse WHERE dt = '${dt}'
    ) w ON i.warehouse_id = w.warehouse_id
    WHERE i.dt = '${dt}'
    GROUP BY i.warehouse_id, i.category1_id
) i
LEFT JOIN (
    -- 当日出库金额（已出库/已签收订单）
    SELECT warehouse_id, category1_id,
           CAST(SUM(split_total_amount) AS DECIMAL(16,2)) AS out_amount
    FROM fresh_dwd.dwd_trade_order_detail_inc
    WHERE dt = '${dt}' AND order_status IN ('1003', '1004')
    GROUP BY warehouse_id, category1_id
) o ON i.warehouse_id = o.warehouse_id AND i.category1_id = o.category1_id
LEFT JOIN (
    SELECT category1_id, MAX(category1_name) AS category1_name
    FROM fresh_dim.dim_item_category WHERE dt = '${dt}' GROUP BY category1_id
) c ON i.category1_id = c.category1_id;


-- ----------------------------------------------------------------------------
-- 4. ads_loss_rate_dt  损耗率日报
-- 口径：只算临期/破损/品质报废，不算盘点亏损（盘亏是管理问题，不是损耗）
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_loss_rate_dt PARTITION (dt = '${dt}')
SELECT
    p.warehouse_id,
    p.category1_id,
    MAX(c.category1_name) AS category1_name,
    CAST(SUM(p.in_amount) AS DECIMAL(16,2)) AS inbound_amount,
    CAST(NVL(SUM(s.scrap_amount), 0) AS DECIMAL(16,2)) AS scrap_amount,
    CAST(NVL(SUM(s.scrap_amount), 0) / NULLIF(SUM(p.in_amount), 0) AS DECIMAL(10,4)) AS loss_rate
FROM (
    SELECT warehouse_id, category1_id,
           CAST(SUM(purchase_amount) AS DECIMAL(16,2)) AS in_amount
    FROM fresh_dwd.dwd_wms_purchase_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id, category1_id
) p
LEFT JOIN (
    SELECT s.warehouse_id, c.category1_id,
           CAST(SUM(s.scrap_amount) AS DECIMAL(16,2)) AS scrap_amount
    FROM (
        SELECT * FROM fresh_ods.ods_wms_scrap_info_inc
        WHERE dt = '${dt}' AND scrap_reason <> '4'
    ) s
    LEFT JOIN (
        SELECT sku_id, category3_id FROM fresh_dim.dim_item_sku_info WHERE dt = '${dt}'
    ) sku ON s.sku_id = sku.sku_id
    LEFT JOIN (
        SELECT category3_id, MAX(category1_id) AS category1_id
        FROM fresh_dim.dim_item_category WHERE dt = '${dt}' GROUP BY category3_id
    ) c ON sku.category3_id = c.category3_id
    GROUP BY s.warehouse_id, c.category1_id
) s ON p.warehouse_id = s.warehouse_id AND p.category1_id = s.category1_id
LEFT JOIN (
    SELECT category1_id, MAX(category1_name) AS category1_name
    FROM fresh_dim.dim_item_category WHERE dt = '${dt}' GROUP BY category1_id
) c ON p.category1_id = c.category1_id
GROUP BY p.warehouse_id, p.category1_id;


-- ----------------------------------------------------------------------------
-- 5. ads_trade_funnel_dt  转化漏斗日报
-- 关键点：分子分母都按用户去重，不按次数；同一用户当日多仓只算一次
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_trade_funnel_dt PARTITION (dt = '${dt}')
SELECT
    NVL(v.warehouse_id, NVL(c2.warehouse_id, NVL(o.warehouse_id, p.warehouse_id))) AS warehouse_id,
    NVL(v.view_user_count, 0)  AS view_user_count,
    NVL(c2.cart_user_count, 0) AS cart_user_count,
    NVL(o.order_user_count, 0) AS order_user_count,
    NVL(p.pay_user_count, 0)   AS pay_user_count,
    CAST(NVL(c2.cart_user_count, 0) / NULLIF(v.view_user_count, 0) AS DECIMAL(10,4))   AS view_to_cart_rate,
    CAST(NVL(o.order_user_count, 0) / NULLIF(c2.cart_user_count, 0) AS DECIMAL(10,4))  AS cart_to_order_rate,
    CAST(NVL(p.pay_user_count, 0) / NULLIF(o.order_user_count, 0) AS DECIMAL(10,4))    AS order_to_pay_rate
FROM (
    SELECT warehouse_id, COUNT(DISTINCT user_id) AS view_user_count
    FROM fresh_dwd.dwd_traffic_page_view_inc
    WHERE dt = '${dt}' AND user_id IS NOT NULL
    GROUP BY warehouse_id
) v
FULL OUTER JOIN (
    SELECT warehouse_id, COUNT(DISTINCT user_id) AS cart_user_count
    FROM fresh_dwd.dwd_trade_cart_add_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id
) c2 ON v.warehouse_id = c2.warehouse_id
FULL OUTER JOIN (
    SELECT warehouse_id, COUNT(DISTINCT user_id) AS order_user_count
    FROM fresh_dwd.dwd_trade_order_detail_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id
) o ON NVL(v.warehouse_id, c2.warehouse_id) = o.warehouse_id
FULL OUTER JOIN (
    SELECT warehouse_id, COUNT(DISTINCT user_id) AS pay_user_count
    FROM fresh_dwd.dwd_trade_pay_detail_suc_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id
) p ON NVL(v.warehouse_id, NVL(c2.warehouse_id, o.warehouse_id)) = p.warehouse_id;


-- ----------------------------------------------------------------------------
-- 6. ads_user_retention  用户留存与回流
-- ----------------------------------------------------------------------------
-- 口径说明（重要）：
--   留存按"观察日"算，不按"新增日"算。
--   即：今天看到的是"昨天新增的人今天回来了多少"，不是"今天新增的人明天回来多少"。
--   原因：T+1 跑批时拿不到未来数据，按观察日算才能当天出数。
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_user_retention PARTITION (dt = '${dt}')
SELECT
    'all' AS user_type,
    COUNT(DISTINCT IF(t.login_date_first = '${dt}', t.user_id, NULL))                 AS new_user_count,
    COUNT(DISTINCT IF(t.login_date_first = DATE_SUB('${dt}', 1)
                      AND t.login_date_last = '${dt}', t.user_id, NULL))             AS retention_1d_count,
    COUNT(DISTINCT IF(t.login_date_first = DATE_SUB('${dt}', 7)
                      AND t.login_date_last = '${dt}', t.user_id, NULL))             AS retention_7d_count,
    CAST(COUNT(DISTINCT IF(t.login_date_first = DATE_SUB('${dt}', 1)
                           AND t.login_date_last = '${dt}', t.user_id, NULL))
         / NULLIF(COUNT(DISTINCT IF(t.login_date_first = DATE_SUB('${dt}', 1), t.user_id, NULL)), 0)
         AS DECIMAL(10,4))                                                           AS retention_1d_rate,
    CAST(COUNT(DISTINCT IF(t.login_date_first = DATE_SUB('${dt}', 7)
                           AND t.login_date_last = '${dt}', t.user_id, NULL))
         / NULLIF(COUNT(DISTINCT IF(t.login_date_first = DATE_SUB('${dt}', 7), t.user_id, NULL)), 0)
         AS DECIMAL(10,4))                                                           AS retention_7d_rate,
    COUNT(DISTINCT IF(t.login_date_last = '${dt}'
                      AND DATEDIFF('${dt}', t.login_date_first) > 30, t.user_id, NULL)) AS back_user_count
FROM fresh_dws.dws_user_login_td t
WHERE t.dt = '${dt}';


-- ----------------------------------------------------------------------------
-- 7. ads_trade_refund_rate  退款率分析（按原因）
-- 关键点：缺货退款率单独拎出来，它是供应链问题，和品质退款不是一回事
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_trade_refund_rate PARTITION (dt = '${dt}')
SELECT
    r.warehouse_id,
    r.category1_id,
    r.refund_reason_type,
    COUNT(1)                                  AS refund_count,
    CAST(SUM(r.refund_amount) AS DECIMAL(16,2)) AS refund_amount,
    CAST(SUM(r.refund_amount) / NULLIF(MAX(p.pay_amount), 0) AS DECIMAL(10,4)) AS refund_rate
FROM fresh_dwd.dwd_trade_refund_inc r
LEFT JOIN (
    SELECT warehouse_id, category1_id,
           CAST(SUM(pay_amount) AS DECIMAL(16,2)) AS pay_amount
    FROM fresh_dwd.dwd_trade_pay_detail_suc_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id, category1_id
) p ON r.warehouse_id = p.warehouse_id AND r.category1_id = p.category1_id
WHERE r.dt = '${dt}' AND r.refund_status = '0705'
GROUP BY r.warehouse_id, r.category1_id, r.refund_reason_type;


-- ----------------------------------------------------------------------------
-- 8. ads_item_category_top  品类销售 TopN
-- 关键点：row_number 分组取 TopN，这是窗口函数必考题
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_item_category_top PARTITION (dt = '${dt}')
SELECT
    category1_id,
    category1_name,
    sku_id,
    sku_name,
    order_count,
    order_amount,
    rank_no
FROM (
    SELECT
        t.*,
        ROW_NUMBER() OVER (PARTITION BY category1_id ORDER BY order_amount DESC) AS rank_no
    FROM (
        SELECT
            s.category1_id,
            MAX(c.category1_name) AS category1_name,
            s.sku_id,
            MAX(s.sku_name)       AS sku_name,
            SUM(s.order_count_1d) AS order_count,
            CAST(SUM(s.order_amount_1d) AS DECIMAL(16,2)) AS order_amount
        FROM fresh_dws.dws_trade_user_sku_order_1d s
        LEFT JOIN (
            SELECT category1_id, MAX(category1_name) AS category1_name
            FROM fresh_dim.dim_item_category WHERE dt = '${dt}' GROUP BY category1_id
        ) c ON s.category1_id = c.category1_id
        WHERE s.dt = '${dt}'
        GROUP BY s.category1_id, s.sku_id
    ) t
) ranked
WHERE rank_no <= 10;


-- ----------------------------------------------------------------------------
-- 9. ads_warehouse_performance  前置仓经营看板
-- 关键点：把交易、履约、库存、损耗四块拼成一张仓级总览，
--         综合评分是加权算的，权重可以调
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_ads.ads_warehouse_performance PARTITION (dt = '${dt}')
SELECT
    w.warehouse_id,
    w.warehouse_name,
    w.city_id,
    NVL(g.order_count, 0)    AS order_count,
    NVL(g.gmv_amount, 0)     AS gmv_amount,
    NVL(g.avg_order_amount, 0) AS avg_order_amount,
    NVL(f.timeout_rate, 0)   AS timeout_rate,
    NVL(i.out_of_stock_rate, 0) AS out_of_stock_rate,
    NVL(l.loss_rate, 0)      AS loss_rate,
    NVL(i.turnover_days, 0)  AS turnover_days,
    -- 综合评分：准时 40% + 缺货 30% + 损耗 30%，满分 100
    CAST(
        40 * (1 - NVL(f.timeout_rate, 0))
      + 30 * (1 - NVL(i.out_of_stock_rate, 0))
      + 30 * (1 - NVL(l.loss_rate, 0))
    AS DECIMAL(10,2)) AS performance_score
FROM (
    SELECT warehouse_id, warehouse_name, city_id
    FROM fresh_dim.dim_wms_warehouse
    WHERE dt = '${dt}' AND status = '1'
) w
LEFT JOIN (
    SELECT warehouse_id,
           COUNT(DISTINCT order_id) AS order_count,
           CAST(SUM(pay_amount) AS DECIMAL(16,2)) AS gmv_amount,
           CAST(SUM(pay_amount) / NULLIF(COUNT(DISTINCT order_id), 0) AS DECIMAL(16,2)) AS avg_order_amount
    FROM fresh_dwd.dwd_trade_pay_detail_suc_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id
) g ON w.warehouse_id = g.warehouse_id
LEFT JOIN (
    SELECT warehouse_id, MAX(timeout_rate) AS timeout_rate
    FROM fresh_ads.ads_fulfill_timeliness_dt
    WHERE dt = '${dt}' GROUP BY warehouse_id
) f ON w.warehouse_id = f.warehouse_id
LEFT JOIN (
    SELECT warehouse_id,
           MAX(out_of_stock_rate) AS out_of_stock_rate,
           MAX(turnover_days)     AS turnover_days
    FROM fresh_ads.ads_inventory_turnover_dt
    WHERE dt = '${dt}' GROUP BY warehouse_id
) i ON w.warehouse_id = i.warehouse_id
LEFT JOIN (
    SELECT warehouse_id,
           CAST(SUM(scrap_amount) / NULLIF(SUM(inbound_amount), 0) AS DECIMAL(10,4)) AS loss_rate
    FROM fresh_ads.ads_loss_rate_dt
    WHERE dt = '${dt}' GROUP BY warehouse_id
) l ON w.warehouse_id = l.warehouse_id;
