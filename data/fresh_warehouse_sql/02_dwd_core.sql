set hive.execution.engine=mr;   -- 开发机 Spark 起不来，DML 统一 MR（SQL 与引擎无关），可随时删

-- ============================================================================
-- 生鲜前置仓数仓 · 核心事实表 SQL（DWD 层）
-- 调度参数：${dt} = 业务日期，格式 yyyy-MM-dd
-- 幂等原则：全部 INSERT OVERWRITE ... PARTITION(dt='${dt}')，重跑不重不漏
-- 版本：v1.0  2026-12-09
-- ============================================================================

-- ============================================================================
-- 【通用去重模板】所有 ODS 增量表都要过这一层
-- ----------------------------------------------------------------------------
-- 为什么必须去重：Maxwell 订阅 binlog，遇到主从切换、网络抖动、重启
-- 都会重复投递同一条记录。不去重，DWD 层金额会翻倍。
--
-- 去重键怎么选：
--   有 update_time 的表（订单主表、支付、退款）→ 按主键分区，取 update_time 最新
--   只有 create_time 的表（订单明细、状态流水）→ 按主键分区，取 create_time 最新
--   纯追加无主键的表（日志）→ 按业务唯一键（mid + ts）去重
-- ============================================================================


-- ============================================================================
-- 1. dwd_trade_order_detail_inc  下单明细事实
-- ----------------------------------------------------------------------------
-- 粒度：一个订单中的一个 SKU
-- 主键：order_id + sku_id
-- 去重：明细表按 id 分区，create_time 取最新
-- 说明：把类目、品牌、仓、温层直接退化进事实表，下游不用反复 join
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_trade_order_detail_inc PARTITION (dt = '${dt}')
SELECT
    od.order_id,
    od.sku_id,
    oi.user_id,
    oi.warehouse_id,
    wh.warehouse_name,
    wh.city_id,
    oi.province_id,
    oi.delivery_slot_id,
    od.sku_name,
    sku.category1_id,
    sku.category1_name,
    sku.category2_id,
    sku.category3_id,
    sku.tm_id,
    sku.temperature_layer,
    sku.sale_type,
    od.order_price,
    od.sku_num,
    od.split_total_amount,
    od.split_activity_amount,
    od.split_coupon_amount,
    oi.order_status,
    oi.create_time,
    current_timestamp() AS etl_time,
    'ods' AS src
FROM (
    -- 明细去重
    SELECT *
    FROM (
        SELECT
            *,
            ROW_NUMBER() OVER (PARTITION BY id ORDER BY create_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_detail_inc
        WHERE dt = '${dt}'
    ) t
    WHERE rn = 1
) od
LEFT JOIN (
    -- 订单主表去重
    SELECT *
    FROM (
        SELECT
            *,
            ROW_NUMBER() OVER (PARTITION BY id ORDER BY operate_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_info_inc
        WHERE dt = '${dt}'
    ) t
    WHERE rn = 1
) oi ON od.order_id = oi.id
LEFT JOIN (
    -- SKU 维度：dim_item_sku_info 已退化类目，一次 join 拿全属性
    SELECT sku_id, sku_name, tm_id, category1_id, category1_name, category2_id, category3_id, temperature_layer, sale_type
    FROM fresh_dim.dim_item_sku_info
    WHERE dt = '${dt}'
) sku ON od.sku_id = sku.sku_id
LEFT JOIN (
    SELECT warehouse_id, warehouse_name, city_id
    FROM fresh_dim.dim_wms_warehouse
    WHERE dt = '${dt}'
) wh ON oi.warehouse_id = wh.warehouse_id;


-- ============================================================================
-- 2. dwd_trade_pay_detail_suc_inc  支付成功明细事实
-- ----------------------------------------------------------------------------
-- 粒度：一个订单中的一个 SKU（支付成功时）
-- 主键：order_id + sku_id
-- 关键点：只取支付成功的订单（payment_status = 1602 已支付）
--         订单状态必须排除已取消，否则会算进 GMV
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_trade_pay_detail_suc_inc PARTITION (dt = '${dt}')
SELECT
    od.order_id,
    od.sku_id,
    oi.user_id,
    oi.warehouse_id,
    wh.warehouse_name,
    wh.city_id,
    oi.province_id,
    sku.category1_id,
    sku.category2_id,
    sku.category3_id,
    sku.tm_id,
    sku.temperature_layer,
    oi.payment_way AS payment_type,
    od.sku_num,
    od.split_total_amount,
    -- 实付金额 = 分摊金额 - 活动优惠 - 优惠券，不含运费
    CAST(od.split_total_amount
         - NVL(od.split_activity_amount, 0)
         - NVL(od.split_coupon_amount, 0) AS DECIMAL(16,2)) AS pay_amount,
    oi.create_time    AS order_time,
    pay.callback_time AS payment_time,
    current_timestamp() AS etl_time,
    'ods' AS src
FROM (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY create_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_detail_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) od
JOIN (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY operate_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_info_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) oi ON od.order_id = oi.id
JOIN (
    -- 支付流水去重，只保留支付成功
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY callback_time DESC) AS rn
        FROM fresh_ods.ods_trade_payment_info_inc
        WHERE dt = '${dt}'
          AND payment_status = '1602'
    ) t WHERE rn = 1
) pay ON oi.id = pay.order_id
LEFT JOIN (
    SELECT sku_id, category1_id, category2_id, category3_id, tm_id, temperature_layer
    FROM fresh_dim.dim_item_sku_info
    WHERE dt = '${dt}'
) sku ON od.sku_id = sku.sku_id
LEFT JOIN (
    SELECT warehouse_id, warehouse_name, city_id
    FROM fresh_dim.dim_wms_warehouse
    WHERE dt = '${dt}'
) wh ON oi.warehouse_id = wh.warehouse_id
-- 排除已取消订单，避免脏 GMV
WHERE oi.order_status <> '1005';


-- ============================================================================
-- 3. dwd_trade_refund_inc  退款事实
-- ----------------------------------------------------------------------------
-- 粒度：一次退款
-- 主键：refund_id
-- 关键点：退款原因分类是生鲜的核心（缺货/品质/超时/用户取消），
--         后面 ADS 的退款率分析全靠这个字段
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_trade_refund_inc PARTITION (dt = '${dt}')
SELECT
    r.id             AS refund_id,
    r.order_id,
    r.sku_id,
    oi.user_id,
    oi.warehouse_id,
    sku.category1_id,
    r.refund_type,
    r.refund_reason_type,
    r.refund_amount,
    r.refund_status,
    r.create_time,
    r.callback_time,
    current_timestamp() AS etl_time
FROM (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY callback_time DESC) AS rn
        FROM fresh_ods.ods_trade_refund_info_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) r
LEFT JOIN (
    SELECT id, user_id, warehouse_id
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY operate_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_info_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) oi ON r.order_id = oi.id
LEFT JOIN (
    SELECT sku_id, category1_id, category3_id
    FROM fresh_dim.dim_item_sku_info
    WHERE dt = '${dt}'
) sku ON r.sku_id = sku.sku_id;


-- ============================================================================
-- 4. dwd_fulfill_delivery_inc  履约配送事实（生鲜特色）
-- ----------------------------------------------------------------------------
-- 粒度：一次订单配送
-- 主键：order_id
-- 关键点：
--   1) 三个时间点从状态流水里"横转竖"取：下单(1001) → 出库(1003) → 签收(1004)
--   2) 时长统一换算成分钟，下游直接用
--   3) 超时阈值按 60 分钟，写死在 DWD，ADS 层可再按不同口径重算
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_fulfill_delivery_inc PARTITION (dt = '${dt}')
SELECT
    oi.id AS order_id,
    oi.user_id,
    oi.warehouse_id,
    wh.warehouse_name,
    wh.city_id,
    oi.delivery_slot_id,
    oi.create_time AS order_time,
    log_t.outbound_time,
    log_t.sign_time,
    -- 拣货时长 = 出库 - 下单
    CAST((unix_timestamp(log_t.outbound_time) - unix_timestamp(oi.create_time)) / 60 AS BIGINT)
        AS pick_duration_min,
    -- 配送时长 = 签收 - 出库
    CAST((unix_timestamp(log_t.sign_time) - unix_timestamp(log_t.outbound_time)) / 60 AS BIGINT)
        AS deliver_duration_min,
    -- 全链路时长 = 签收 - 下单
    CAST((unix_timestamp(log_t.sign_time) - unix_timestamp(oi.create_time)) / 60 AS BIGINT)
        AS total_duration_min,
    CASE
        WHEN (unix_timestamp(log_t.sign_time) - unix_timestamp(oi.create_time)) / 60 > 60 THEN '1'
        ELSE '0'
    END AS is_timeout,
    oi.tracking_no AS rider_id,
    current_timestamp() AS etl_time
FROM (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY operate_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_info_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) oi
JOIN (
    -- 状态流水横转竖：一行订单一条记录，三个时间点三个字段
    SELECT
        order_id,
        MAX(CASE WHEN order_status = '1003' THEN create_time END) AS outbound_time,
        MAX(CASE WHEN order_status = '1004' THEN create_time END) AS sign_time
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY order_id, order_status ORDER BY create_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_status_log_inc
        WHERE dt = '${dt}'
    ) t
    WHERE rn = 1
    GROUP BY order_id
) log_t ON oi.id = log_t.order_id
LEFT JOIN (
    SELECT warehouse_id, warehouse_name, city_id
    FROM fresh_dim.dim_wms_warehouse
    WHERE dt = '${dt}'
) wh ON oi.warehouse_id = wh.warehouse_id
-- 只保留真正走完履约的订单：有出库且有签收
WHERE log_t.outbound_time IS NOT NULL
  AND log_t.sign_time IS NOT NULL;


-- ============================================================================
-- 5. dwd_inventory_sku_1d  库存周期快照事实（生鲜核心）
-- ----------------------------------------------------------------------------
-- 粒度：前置仓 + SKU + 日期
-- 主键：warehouse_id + sku_id
-- 关键点：
--   期末库存 = 当日库存快照的 stock_qty
--   期初库存 = 期末 - 当日入库 + 当日出库   （倒推，避免全量累加）
--   出库量   = 当日已出库订单的件数
--   入库量   = 当日采购入库件数
--   售罄     = 期末库存 = 0 且当日有销量
--   缺货     = 期末库存 <= 安全库存阈值
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_inventory_sku_1d PARTITION (dt = '${dt}')
SELECT
    s.warehouse_id,
    s.sku_id,
    sku.category1_id,
    sku.temperature_layer,
    -- 期初 = 期末 - 入库 + 出库
    NVL(s.stock_qty, 0) - NVL(inb.in_qty, 0) + NVL(outb.out_qty, 0) AS begin_stock_qty,
    NVL(s.stock_qty, 0)                                            AS end_stock_qty,
    NVL(inb.in_qty, 0)                                             AS in_qty,
    NVL(outb.out_qty, 0)                                           AS out_qty,
    CAST(NVL(s.stock_qty, 0) * NVL(sku.price, 0) AS DECIMAL(16,2))  AS stock_amount,
    CASE WHEN NVL(s.stock_qty, 0) = 0 AND NVL(outb.out_qty, 0) > 0 THEN '1' ELSE '0' END
        AS is_sold_out,
    CASE WHEN NVL(s.stock_qty, 0) <= NVL(s.safety_stock_qty, 0) THEN '1' ELSE '0' END
        AS is_out_of_stock,
    current_timestamp() AS etl_time
FROM (
    SELECT * FROM fresh_ods.ods_item_sku_stock_full WHERE dt = '${dt}'
) s
LEFT JOIN (
    -- 当日出库量：按仓 + SKU 汇总已出库订单的件数
    SELECT
        oi.warehouse_id,
        od.sku_id,
        SUM(od.sku_num) AS out_qty
    FROM fresh_ods.ods_trade_order_detail_inc od
    JOIN fresh_ods.ods_trade_order_info_inc oi ON od.order_id = oi.id
    WHERE od.dt = '${dt}'
      AND oi.dt = '${dt}'
      AND oi.order_status IN ('1003', '1004')
    GROUP BY oi.warehouse_id, od.sku_id
) outb ON s.warehouse_id = outb.warehouse_id AND s.sku_id = outb.sku_id
LEFT JOIN (
    -- 当日入库量
    SELECT
        warehouse_id,
        sku_id,
        SUM(purchase_qty) AS in_qty
    FROM fresh_ods.ods_wms_purchase_info_inc
    WHERE dt = '${dt}'
    GROUP BY warehouse_id, sku_id
) inb ON s.warehouse_id = inb.warehouse_id AND s.sku_id = inb.sku_id
LEFT JOIN (
    SELECT sku_id, category1_id, category3_id, temperature_layer, price
    FROM fresh_dim.dim_item_sku_info
    WHERE dt = '${dt}'
) sku ON s.sku_id = sku.sku_id;


-- ============================================================================
-- 6. dwd_trade_cart_add_inc  加购事实
-- ----------------------------------------------------------------------------
-- 粒度：一次加购
-- 主键：id
-- 关键点：加购是转化漏斗的第一环，脏数据少但量级大，
--         这里只做去重和仓维度补齐，不做复杂加工
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_trade_cart_add_inc PARTITION (dt = '${dt}')
SELECT
    c.id,
    c.user_id,
    c.sku_id,
    c.warehouse_id,
    c.cart_price,
    c.sku_num,
    c.create_time,
    current_timestamp() AS etl_time
FROM (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY update_time DESC) AS rn
        FROM fresh_ods.ods_trade_cart_info_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) c;


-- ============================================================================
-- 7. dwd_dirty_log  脏数据隔离（配套，不是独立事实表）
-- ----------------------------------------------------------------------------
-- 思路：DWD 加工时把异常记录捞出来单独存，不丢弃、不污染主表
-- 设计原则：数据不能随便丢，丢了就查不出问题；也不能混进主表，
--          混进去下游指标全错。所以单独隔离 + 计数 + 告警。
-- ============================================================================

INSERT OVERWRITE TABLE fresh_dwd.dwd_dirty_log PARTITION (dt = '${dt}')
SELECT
    'ods_trade_order_detail_inc' AS source_table,
    'negative_amount'            AS dirty_type,
    CONCAT(order_id, '_', sku_id) AS record_key,
    CONCAT('order_price=', order_price, ', sku_num=', sku_num) AS raw_content,
    current_timestamp() AS etl_time
FROM fresh_ods.ods_trade_order_detail_inc
WHERE dt = '${dt}'
  AND (order_price < 0 OR sku_num <= 0)

UNION ALL

SELECT
    'ods_trade_order_info_inc',
    'null_pk',
    NVL(id, 'NULL'),
    CONCAT('create_time=', NVL(create_time, 'NULL')),
    current_timestamp()
FROM fresh_ods.ods_trade_order_info_inc
WHERE dt = '${dt}'
  AND id IS NULL;


-- ============================================================================
-- 8. 补数脚本示例（Shell）
-- ----------------------------------------------------------------------------
-- 用途：某天跑失败或数据有误时，指定日期区间重跑
-- 幂等保证：每张表都是 INSERT OVERWRITE PARTITION，重跑覆盖同一天分区
-- ============================================================================
--
-- #!/bin/bash
-- # backfill.sh  用法: sh backfill.sh 2026-12-01 2026-12-05
-- start_date=$1
-- end_date=$2
--
-- curr=$start_date
-- while [[ "$curr" < "$end_date" || "$curr" == "$end_date" ]]; do
--     echo "===== 补数日期: $curr ====="
--     hive -e "INSERT OVERWRITE TABLE fresh_dwd.dwd_trade_order_detail_inc PARTITION(dt='$curr')
--              SELECT ... WHERE dt='$curr';"
--     if [ $? -ne 0 ]; then
--         echo "补数失败: $curr"
--         exit 1
--     fi
--     curr=$(date -d "$curr +1 day" +%F)
-- done
-- echo "补数完成: $start_date ~ $end_date"
