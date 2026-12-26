set hive.execution.engine=mr;   -- 开发机 Spark 起不来，DML 统一 MR（SQL 与引擎无关），可随时删

-- ============================================================================
-- 04b_SQL_DIM.sql   DIM 层加工脚本（7 张维度表）
-- 项目：生鲜前置仓离线数仓（fresh_* 60 表）
-- 执行顺序：先跑本文件，再跑 DWD（DWD 里的 join 全部依赖这些维表有数据）
-- 执行命令：hive --hivevar dt=2026-12-01 -f 04b_SQL_DIM.sql
-- 说明：
--   1) DIM 均为全量快照表，每天只写当天分区 dt，天然幂等，可随时重跑；
--   2) 设计要点：维度表"先拉齐再加工事实"的顺序，以及"全量快照 vs 拉链表"取舍。
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1. 类目维度（三级拍平）
--    设计要点：三级类目两两 join 拍平成一棵"扁平"类目树，ADS 按任意层级聚合都不必再回查；
--              这样按任意类目层级聚合都不用回查维表。
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_item_category PARTITION (dt = '${dt}')
SELECT
       c3.id         AS category3_id,
       c3.name       AS category3_name,
       c2.id         AS category2_id,
       c2.name       AS category2_name,
       c1.id         AS category1_id,
       c1.name       AS category1_name
FROM fresh_ods.ods_item_base_category3_full c3
JOIN fresh_ods.ods_item_base_category2_full c2
  ON c3.category2_id = c2.id AND c2.dt = '${dt}'
JOIN fresh_ods.ods_item_base_category1_full c1
  ON c2.category1_id = c1.id AND c1.dt = '${dt}'
WHERE c3.dt = '${dt}';

-- ----------------------------------------------------------------------------
-- 2. SPU 维度
--    spu 只挂三级类目，名称直接来自 ODS 全量表
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_item_spu_info PARTITION (dt = '${dt}')
SELECT
       spu.id           AS spu_id,
       spu.spu_name     AS spu_name,
       spu.description  AS description,
       spu.category3_id AS category3_id,
       spu.tm_id        AS tm_id
FROM fresh_ods.ods_item_spu_info_full spu
WHERE spu.dt = '${dt}';

-- ----------------------------------------------------------------------------
-- 3. SKU 维度（核心维表，DWD 订单/退款/库存都在 join 它）
--    一次 join 拿全：SPU 无必要字段则不 join，只拿品牌 + 类目拍平。
--    设计要点：维表加工"一次 join 拿全属性，不要重复 join 同一张维表"。
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_item_sku_info PARTITION (dt = '${dt}')
SELECT
       sku.id               AS sku_id,
       sku.sku_name         AS sku_name,
       sku.spu_id           AS spu_id,
       sku.price            AS price,
       sku.tm_id            AS tm_id,
       tm.tm_name           AS tm_name,
       c.category1_id       AS category1_id,
       c.category1_name     AS category1_name,
       c.category2_id       AS category2_id,
       c.category2_name     AS category2_name,
       c.category3_id       AS category3_id,
       c.category3_name     AS category3_name,
       sku.temperature_layer AS temperature_layer,
       sku.shelf_life_days  AS shelf_life_days,
       sku.sale_type        AS sale_type,
       sku.weight           AS weight
FROM fresh_ods.ods_item_sku_info_full sku
JOIN fresh_ods.ods_item_base_brand_full tm
  ON sku.tm_id = tm.id AND tm.dt = '${dt}'
JOIN fresh_dim.dim_item_category c
  ON sku.category3_id = c.category3_id AND c.dt = '${dt}'
WHERE sku.dt = '${dt}';

-- ----------------------------------------------------------------------------
-- 4. 用户维度（拉链表演示版）
--    模拟器用户"注册后不变"，变化场景没有增量，所以这里直接全量覆盖：
--      start_date = 注册日期，end_date = '9999-12-31'（表示当前有效）
--    生产拉链标准写法（有 update 时拆链）在注释里给出，供参考。
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_user_info PARTITION (dt = '${dt}')
SELECT
       u.id           AS user_id,
       u.login_name   AS login_name,
       u.nick_name    AS nick_name,
       u.name         AS name,
       u.phone_num    AS phone_num,
       u.email        AS email,
       u.user_level   AS user_level,
       u.birthday     AS birthday,
       u.gender       AS gender,
       addr.province_id AS province_id,
       SUBSTRING(u.create_time, 1, 10) AS start_date,   -- 注册日期
       '9999-12-31'   AS end_date
FROM fresh_ods.ods_user_user_info_full u
LEFT JOIN (
    SELECT user_id, province_id,
           ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY is_default DESC, id) AS rn
    FROM fresh_ods.ods_user_user_address_full
    WHERE dt = '${dt}'
) addr
  ON u.id = addr.user_id AND addr.rn = 1
WHERE u.dt = '${dt}';

/*
-- 【生产拉链标准写法（有变更时拆链），仅供参考】
-- 1) 先取"今日新增+今日变化"的用户：今日快照 diff 昨日快照
--    （主键同但字段不同 = 变化；昨日没有 = 新增），start_date=今日，end_date=9999-12-31；
-- 2) 再取"昨日有效且今日无变化"的记录，保持原 start/end 不变；
-- 3) 最后把"昨日有效但今日变化"的旧记录闭合：end_date=昨天
-- 三部分 UNION ALL 后写当日分区。拉链表维护按这套写法即可。
*/

-- ----------------------------------------------------------------------------
-- 5. 地区维度
--    本项目仅覆盖 3 城（北京/上海/杭州），由仓城市字典构建；
--    注意：用户地址表里的 city_id 是模拟随机区间（110100~330199），不代表真实区划，
--    所以区域维只与仓侧 city_id 对齐（dim_wms_warehouse 用它取名），不做地址精确关联。
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_user_province PARTITION (dt = '${dt}')
SELECT province_id, province_name, city_id, city_name, region_id, region_name
FROM (
    SELECT '110000' AS province_id, '北京' AS province_name, '110000' AS city_id, '北京' AS city_name, '1' AS region_id, '华北' AS region_name
    UNION ALL
    SELECT '310000', '上海', '310000', '上海', '2', '华东'
    UNION ALL
    SELECT '330000', '浙江', '330100', '杭州', '2', '华东'
) t;

-- ----------------------------------------------------------------------------
-- 6. 前置仓维度
--    仓表 join 区域维补城市名
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_wms_warehouse PARTITION (dt = '${dt}')
SELECT
       w.id                AS warehouse_id,
       w.warehouse_name    AS warehouse_name,
       w.city_id           AS city_id,
       p.city_name         AS city_name,
       w.address           AS address,
       w.area_sqm          AS area_sqm,
       w.service_radius_km AS service_radius_km,
       w.open_date         AS open_date,
       w.status            AS status
FROM fresh_ods.ods_wms_warehouse_full w
LEFT JOIN fresh_dim.dim_user_province p
  ON w.city_id = p.city_id AND p.dt = '${dt}'
WHERE w.dt = '${dt}';

-- ----------------------------------------------------------------------------
-- 7. 优惠券维度
--    定义类数据，直接取全量
-- ----------------------------------------------------------------------------
INSERT OVERWRITE TABLE fresh_dim.dim_mk_coupon_info PARTITION (dt = '${dt}')
SELECT
       id                AS coupon_id,
       coupon_name       AS coupon_name,
       coupon_type       AS coupon_type,
       condition_amount  AS condition_amount,
       benefit_amount    AS benefit_amount,
       start_time        AS start_time,
       end_time          AS end_time
FROM fresh_ods.ods_mk_coupon_info_full
WHERE dt = '${dt}';

-- ============================================================================
-- 验证（可选）：
--   SELECT dt, COUNT(*) FROM fresh_dim.dim_item_sku_info  WHERE dt='${dt}' GROUP BY dt;
--   SELECT dt, COUNT(*) FROM fresh_dim.dim_user_info      WHERE dt='${dt}' GROUP BY dt;
-- 期望：sku 维 ≈ 211 行，用户维 = 30000 行（与模拟器静态表数量一致）
-- ============================================================================