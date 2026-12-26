set hive.execution.engine=mr;   -- 开发机 Spark 起不来，DML 统一 MR（SQL 与引擎无关），可随时删

-- ============================================================================
-- 生鲜前置仓数仓 · 剩余 DWD（5 张）——由 04_SQL_剩余DWD_DWS_ADS.sql 拆分
-- 调度执行：hive -f 04_1_剩余DWD.sql --hivevar dt=2026-12-01
-- 调度参数：${dt} = 业务日期，格式 yyyy-MM-dd
-- 幂等原则：全部 INSERT OVERWRITE ... PARTITION(dt='${dt}')
-- 版本：v1.0  2026-12-11
-- ============================================================================

-- ============================================================================
-- 【补充建表】损耗数据源
-- ----------------------------------------------------------------------------
-- 前面 23 张 ODS 里漏了一张：报废/损耗单。没有它，损耗率算不出来。
-- 损耗是生鲜的核心指标，必须补上这张表。
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_ods.ods_wms_scrap_info_inc (
    id            STRING   COMMENT '报废单id',
    warehouse_id  STRING   COMMENT '前置仓id',
    sku_id        STRING   COMMENT 'skuId',
    batch_no      STRING   COMMENT '批次号',
    scrap_qty     INT      COMMENT '报废数量',
    scrap_amount  DECIMAL(16,2) COMMENT '报废金额',
    scrap_reason  STRING   COMMENT '报废原因: 1临期 2破损 3品质 4盘点亏损',
    create_time   STRING   COMMENT '报废时间'
) COMMENT '报废单(损耗来源)'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');


-- ============================================================================
-- 一、剩余 DWD（5 张）
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 7. dwd_traffic_page_view_inc  页面浏览事实
-- 粒度：一次页面浏览
-- 关键点：日志表没有主键，用 mid + ts + page_id 组合去重
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dwd.dwd_traffic_page_view_inc PARTITION (dt = '${dt}')
SELECT
    mid,
    uid AS user_id,
    is_new,
    channel,
    page_id,
    during_time,
    item_id,
    source_type,
    last_page_id,
    warehouse_id,
    ts,
    current_timestamp() AS etl_time
FROM (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY mid, ts, page_id ORDER BY ts) AS rn
    FROM fresh_ods.ods_traffic_log_inc
    WHERE dt = '${dt}'
) t
WHERE rn = 1;


-- ----------------------------------------------------------------------------
-- 8. dwd_wms_purchase_inc  采购入库事实
-- 粒度：一次入库
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dwd.dwd_wms_purchase_inc PARTITION (dt = '${dt}')
SELECT
    p.id AS purchase_id,
    p.warehouse_id,
    p.sku_id,
    c.category1_id,
    p.purchase_qty,
    p.purchase_amount,
    p.supplier_name,
    p.batch_no,
    p.expire_date,
    p.inbound_time,
    current_timestamp() AS etl_time
FROM (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY inbound_time DESC) AS rn
        FROM fresh_ods.ods_wms_purchase_info_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) p
LEFT JOIN (
    SELECT sku_id, category3_id FROM fresh_dim.dim_item_sku_info WHERE dt = '${dt}'
) sku ON p.sku_id = sku.sku_id
LEFT JOIN (
    SELECT category3_id, MAX(category1_id) AS category1_id
    FROM fresh_dim.dim_item_category WHERE dt = '${dt}' GROUP BY category3_id
) c ON sku.category3_id = c.category3_id;


-- ----------------------------------------------------------------------------
-- 9. dwd_trade_order_cancel_inc  取消订单事实
-- 粒度：一次取消
-- 关键点：取消原因必须能归到"缺货"，否则缺货率算不出来
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dwd.dwd_trade_order_cancel_inc PARTITION (dt = '${dt}')
SELECT
    oi.id AS order_id,
    oi.user_id,
    oi.warehouse_id,
    -- 取消原因取订单主表的备注字段（状态流水表没有该列）
    NVL(oi.order_comment, '0') AS cancel_reason,
    log_t.cancel_time AS create_time,
    current_timestamp() AS etl_time
FROM (
    SELECT id, user_id, warehouse_id, order_comment
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY operate_time DESC) AS rn
        FROM fresh_ods.ods_trade_order_info_inc
        WHERE dt = '${dt}' AND order_status = '1005'
    ) t WHERE rn = 1
) oi
LEFT JOIN (
    SELECT
        order_id,
        MAX(CASE WHEN order_status = '1005' THEN create_time END) AS cancel_time
    FROM fresh_ods.ods_trade_order_status_log_inc
    WHERE dt = '${dt}'
    GROUP BY order_id
) log_t ON oi.id = log_t.order_id;


-- ----------------------------------------------------------------------------
-- 10. dwd_user_login_inc  登录事实
-- 粒度：一次登录
-- ----------------------------------------------------------------------------

INSERT OVERWRITE TABLE fresh_dwd.dwd_user_login_inc PARTITION (dt = '${dt}')
SELECT
    l.user_id,
    l.ip,
    l.login_type,
    l.create_time,
    current_timestamp() AS etl_time
FROM (
    SELECT *
    FROM (
        SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY create_time DESC) AS rn
        FROM fresh_ods.ods_user_user_login_log_inc
        WHERE dt = '${dt}'
    ) t WHERE rn = 1
) l;


-- ----------------------------------------------------------------------------
-- 11. dwd_item_favor_inc  收藏事实（暂不执行）
-- 说明：ODS 层没有 ods_item_favor_info_inc 源表（业务未采集收藏数据），
--       该 DML 无源可跑，注释保留后续接入收藏源数据后启用。
-- ----------------------------------------------------------------------------

-- INSERT OVERWRITE TABLE fresh_dwd.dwd_item_favor_inc PARTITION (dt = '${dt}')
-- SELECT
--     f.id,
--     f.user_id,
--     f.sku_id,
--     f.create_time,
--     current_timestamp() AS etl_time
-- FROM (
--     SELECT *
--     FROM (
--         SELECT *, ROW_NUMBER() OVER (PARTITION BY id ORDER BY create_time DESC) AS rn
--         FROM fresh_ods.ods_item_favor_info_inc
--         WHERE dt = '${dt}'
--     ) t WHERE rn = 1
-- ) f;


