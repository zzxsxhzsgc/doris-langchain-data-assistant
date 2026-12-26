-- ============================================================================
-- 生鲜前置仓数据仓库 · 建表语句
-- 库：fresh_ods / fresh_dim / fresh_dwd / fresh_dws / fresh_ads
-- 存储：ORC + SNAPPY，按 dt 分区（dt = 业务日期，非跑批日期）
-- 版本：v1.0  2026-12-09
-- ============================================================================

CREATE DATABASE IF NOT EXISTS fresh_ods  COMMENT '贴源层';
CREATE DATABASE IF NOT EXISTS fresh_dim  COMMENT '公共维度层';
CREATE DATABASE IF NOT EXISTS fresh_dwd  COMMENT '明细事实层';
CREATE DATABASE IF NOT EXISTS fresh_dws  COMMENT '轻度汇总层';
CREATE DATABASE IF NOT EXISTS fresh_ads  COMMENT '应用数据层';

-- ============================================================================
-- 一、ODS 层（23 张）
-- ============================================================================

-- ---------- 1.1 全量快照（13 张） ----------

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_base_category1_full (
    id            STRING   COMMENT '一级类目id',
    name          STRING   COMMENT '一级类目名称',
    create_time   STRING   COMMENT '创建时间',
    update_time   STRING   COMMENT '更新时间'
) COMMENT '一级类目'
PARTITIONED BY (dt STRING COMMENT '分区日期')
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_base_category2_full (
    id            STRING   COMMENT '二级类目id',
    name          STRING   COMMENT '二级类目名称',
    category1_id  STRING   COMMENT '一级类目id',
    create_time   STRING   COMMENT '创建时间',
    update_time   STRING   COMMENT '更新时间'
) COMMENT '二级类目'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_base_category3_full (
    id            STRING   COMMENT '三级类目id',
    name          STRING   COMMENT '三级类目名称',
    category2_id  STRING   COMMENT '二级类目id',
    create_time   STRING   COMMENT '创建时间',
    update_time   STRING   COMMENT '更新时间'
) COMMENT '三级类目'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_base_brand_full (
    id            STRING   COMMENT '品牌id',
    tm_name       STRING   COMMENT '品牌名称',
    create_time   STRING   COMMENT '创建时间',
    update_time   STRING   COMMENT '更新时间'
) COMMENT '品牌'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_sku_info_full (
    id                STRING   COMMENT 'skuId',
    spu_id            STRING   COMMENT 'spuId',
    price             DECIMAL(16,2) COMMENT '售价',
    sku_name          STRING   COMMENT 'sku名称',
    sku_desc          STRING   COMMENT 'sku描述',
    weight            DECIMAL(10,2) COMMENT '重量(克)',
    tm_id             STRING   COMMENT '品牌id',
    category3_id      STRING   COMMENT '三级类目id',
    is_sale           STRING   COMMENT '是否在售 1是0否',
    temperature_layer STRING   COMMENT '温层: normal常温/chilled冷藏/frozen冷冻',
    shelf_life_days   INT      COMMENT '保质期天数',
    sale_type         STRING   COMMENT '售卖方式: weight称重/piece计件',
    create_time       STRING   COMMENT '创建时间',
    update_time       STRING   COMMENT '更新时间'
) COMMENT 'SKU信息'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_spu_info_full (
    id            STRING   COMMENT 'spuId',
    spu_name      STRING   COMMENT 'spu名称',
    description   STRING   COMMENT '描述',
    category3_id  STRING   COMMENT '三级类目id',
    tm_id         STRING   COMMENT '品牌id',
    create_time   STRING   COMMENT '创建时间',
    update_time   STRING   COMMENT '更新时间'
) COMMENT 'SPU信息'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_user_user_info_full (
    id            STRING   COMMENT '用户id',
    login_name    STRING   COMMENT '登录名',
    nick_name     STRING   COMMENT '昵称',
    name          STRING   COMMENT '真实姓名',
    phone_num     STRING   COMMENT '手机号',
    email         STRING   COMMENT '邮箱',
    user_level    STRING   COMMENT '用户等级',
    birthday      STRING   COMMENT '生日',
    gender        STRING   COMMENT '性别 M男 F女',
    create_time   STRING   COMMENT '注册时间',
    operate_time  STRING   COMMENT '操作时间'
) COMMENT '用户信息'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_user_user_address_full (
    id             STRING   COMMENT '地址id',
    user_id        STRING   COMMENT '用户id',
    province_id    STRING   COMMENT '省份id',
    city_id        STRING   COMMENT '城市id',
    district_id    STRING   COMMENT '区县id',
    detail_address STRING   COMMENT '详细地址',
    consignee      STRING   COMMENT '收件人',
    phone_num      STRING   COMMENT '收件人电话',
    is_default     STRING   COMMENT '是否默认 1是0否',
    create_time    STRING   COMMENT '创建时间',
    update_time    STRING   COMMENT '更新时间'
) COMMENT '用户收货地址'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_wms_warehouse_full (
    id                STRING   COMMENT '前置仓id',
    warehouse_name    STRING   COMMENT '仓名称',
    city_id           STRING   COMMENT '城市id',
    address           STRING   COMMENT '仓地址',
    area_sqm          DECIMAL(10,2) COMMENT '面积(平方米)',
    service_radius_km DECIMAL(6,2) COMMENT '服务半径(公里)',
    open_date         STRING   COMMENT '开业日期',
    status            STRING   COMMENT '状态 1营业0停业',
    create_time       STRING   COMMENT '创建时间',
    update_time       STRING   COMMENT '更新时间'
) COMMENT '前置仓'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_wms_delivery_slot_full (
    id          STRING   COMMENT '时段id',
    slot_start  STRING   COMMENT '时段开始 HH:mm',
    slot_end    STRING   COMMENT '时段结束 HH:mm',
    capacity    INT      COMMENT '时段运力上限(单)',
    status      STRING   COMMENT '状态 1可用0停用',
    create_time STRING   COMMENT '创建时间',
    update_time STRING   COMMENT '更新时间'
) COMMENT '配送时段'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_sku_stock_full (
    id                STRING   COMMENT '库存id',
    sku_id            STRING   COMMENT 'skuId',
    warehouse_id      STRING   COMMENT '前置仓id',
    stock_qty         INT      COMMENT '库存数量',
    available_qty     INT      COMMENT '可售数量',
    safety_stock_qty  INT      COMMENT '安全库存阈值',
    update_time       STRING   COMMENT '更新时间'
) COMMENT '当前库存快照'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_mk_coupon_info_full (
    id                STRING   COMMENT '优惠券id',
    coupon_name       STRING   COMMENT '优惠券名称',
    coupon_type       STRING   COMMENT '类型: cash满减/discount折扣',
    condition_amount  DECIMAL(16,2) COMMENT '使用门槛金额',
    benefit_amount    DECIMAL(16,2) COMMENT '优惠金额',
    start_time        STRING   COMMENT '生效时间',
    end_time          STRING   COMMENT '失效时间',
    create_time       STRING   COMMENT '创建时间',
    update_time       STRING   COMMENT '更新时间'
) COMMENT '优惠券定义'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_mk_activity_info_full (
    id              STRING   COMMENT '活动id',
    activity_name   STRING   COMMENT '活动名称',
    activity_type   STRING   COMMENT '活动类型',
    start_time      STRING   COMMENT '开始时间',
    end_time        STRING   COMMENT '结束时间',
    create_time     STRING   COMMENT '创建时间',
    update_time     STRING   COMMENT '更新时间'
) COMMENT '活动信息'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ---------- 1.2 增量流水（9 张） ----------

CREATE TABLE IF NOT EXISTS fresh_ods.ods_trade_cart_info_inc (
    id            STRING   COMMENT '购物车id',
    user_id       STRING   COMMENT '用户id',
    sku_id        STRING   COMMENT 'skuId',
    cart_price    DECIMAL(16,2) COMMENT '加入时价格',
    sku_num       INT      COMMENT '数量',
    warehouse_id  STRING   COMMENT '前置仓id',
    create_time   STRING   COMMENT '创建时间',
    update_time   STRING   COMMENT '更新时间'
) COMMENT '加购明细'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_trade_order_info_inc (
    id                      STRING   COMMENT '订单id',
    consignee               STRING   COMMENT '收货人',
    consignee_tel           STRING   COMMENT '收货电话',
    total_amount            DECIMAL(16,2) COMMENT '订单总额',
    order_status            STRING   COMMENT '订单状态: 1001待支付 1002已支付 1003已出库 1004已签收 1005已取消',
    user_id                 STRING   COMMENT '用户id',
    payment_way             STRING   COMMENT '支付方式',
    delivery_address        STRING   COMMENT '收货地址',
    order_comment           STRING   COMMENT '订单备注',
    out_trade_no            STRING   COMMENT '外部交易号',
    create_time             STRING   COMMENT '下单时间',
    operate_time            STRING   COMMENT '操作时间',
    expire_time             STRING   COMMENT '支付过期时间',
    process_status          STRING   COMMENT '进度状态',
    tracking_no             STRING   COMMENT '物流单号',
    warehouse_id            STRING   COMMENT '前置仓id',
    delivery_slot_id        STRING   COMMENT '配送时段id',
    province_id             STRING   COMMENT '省份id',
    activity_reduce_amount  DECIMAL(16,2) COMMENT '活动优惠金额',
    coupon_reduce_amount    DECIMAL(16,2) COMMENT '优惠券抵扣金额',
    original_total_amount   DECIMAL(16,2) COMMENT '原始金额',
    freight_fee             DECIMAL(16,2) COMMENT '配送费'
) COMMENT '订单主表'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_trade_order_detail_inc (
    id                      STRING   COMMENT '明细id',
    order_id                STRING   COMMENT '订单id',
    sku_id                  STRING   COMMENT 'skuId',
    sku_name                STRING   COMMENT 'sku名称',
    img_url                 STRING   COMMENT '图片',
    order_price             DECIMAL(16,2) COMMENT '下单单价',
    sku_num                 INT      COMMENT '数量',
    create_time             STRING   COMMENT '创建时间',
    source_type             STRING   COMMENT '来源类型',
    source_id               STRING   COMMENT '来源id',
    split_total_amount      DECIMAL(16,2) COMMENT '分摊总金额',
    split_activity_amount   DECIMAL(16,2) COMMENT '分摊活动优惠',
    split_coupon_amount     DECIMAL(16,2) COMMENT '分摊优惠券'
) COMMENT '订单明细'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_trade_order_status_log_inc (
    order_id      STRING   COMMENT '订单id',
    order_status  STRING   COMMENT '订单状态',
    create_time   STRING   COMMENT '状态变更时间'
) COMMENT '订单状态流水'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_trade_payment_info_inc (
    id              STRING   COMMENT '支付id',
    out_trade_no    STRING   COMMENT '外部交易号',
    order_id        STRING   COMMENT '订单id',
    user_id         STRING   COMMENT '用户id',
    payment_type    STRING   COMMENT '支付类型',
    trade_no        STRING   COMMENT '支付流水号',
    total_amount    DECIMAL(16,2) COMMENT '支付金额',
    subject         STRING   COMMENT '支付主题',
    payment_status  STRING   COMMENT '支付状态: 1601待支付 1602支付成功',
    create_time     STRING   COMMENT '创建时间',
    callback_time   STRING   COMMENT '回调时间'
) COMMENT '支付流水'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_trade_refund_info_inc (
    id                  STRING   COMMENT '退款id',
    order_id            STRING   COMMENT '订单id',
    sku_id              STRING   COMMENT 'skuId',
    refund_type         STRING   COMMENT '退款类型: 1整单 2单品',
    refund_reason_type  STRING   COMMENT '退款原因: 1缺货 2品质 3超时 4用户取消',
    refund_amount       DECIMAL(16,2) COMMENT '退款金额',
    refund_status       STRING   COMMENT '退款状态: 0701退款申请 0705退款完成（07=退款域 01=申请 05=完成，项目自定义枚举）',
    create_time         STRING   COMMENT '申请时间',
    callback_time       STRING   COMMENT '退款完成时间'
) COMMENT '退款单'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_wms_purchase_info_inc (
    id              STRING   COMMENT '入库单id',
    warehouse_id    STRING   COMMENT '前置仓id',
    sku_id          STRING   COMMENT 'skuId',
    purchase_qty    INT      COMMENT '入库数量',
    purchase_amount DECIMAL(16,2) COMMENT '入库金额',
    supplier_name   STRING   COMMENT '供应商',
    batch_no        STRING   COMMENT '批次号',
    produce_date    STRING   COMMENT '生产日期',
    expire_date     STRING   COMMENT '到期日期',
    inbound_time    STRING   COMMENT '入库时间'
) COMMENT '采购入库'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_user_user_login_log_inc (
    id          STRING   COMMENT '日志id',
    user_id     STRING   COMMENT '用户id',
    ip          STRING   COMMENT '登录ip',
    login_type  STRING   COMMENT '登录类型',
    create_time STRING   COMMENT '登录时间'
) COMMENT '用户登录日志'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ods.ods_item_review_info_inc (
    id          STRING   COMMENT '评价id',
    user_id     STRING   COMMENT '用户id',
    sku_id      STRING   COMMENT 'skuId',
    order_id    STRING   COMMENT '订单id',
    review      STRING   COMMENT '评价内容',
    star        STRING   COMMENT '星级 1-5',
    create_time STRING   COMMENT '评价时间'
) COMMENT '商品评价'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ---------- 1.3 日志（1 张） ----------

CREATE TABLE IF NOT EXISTS fresh_ods.ods_traffic_log_inc (
    line          STRING   COMMENT '原始日志行',
    ts            BIGINT   COMMENT '事件时间戳(ms)',
    uid           STRING   COMMENT '用户id',
    appid         STRING   COMMENT '应用id',
    app_version   STRING   COMMENT '版本号',
    channel       STRING   COMMENT '渠道',
    is_new        STRING   COMMENT '是否新用户 1是0否',
    mid           STRING   COMMENT '设备id',
    page_id       STRING   COMMENT '页面id',
    during_time   BIGINT   COMMENT '停留时长(ms)',
    item_id       STRING   COMMENT '商品id',
    item_type     STRING   COMMENT '商品类型',
    source_type   STRING   COMMENT '跳转来源类型',
    last_page_id  STRING   COMMENT '上一页面id',
    warehouse_id  STRING   COMMENT '命中前置仓id',
    error_code    STRING   COMMENT '错误码'
) COMMENT '埋点日志'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ============================================================================
-- 二、DIM 层（7 张）
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_dim.dim_user_info (
    user_id        STRING   COMMENT '用户id',
    login_name     STRING   COMMENT '登录名',
    nick_name      STRING   COMMENT '昵称',
    name           STRING   COMMENT '姓名',
    phone_num      STRING   COMMENT '手机号',
    email          STRING   COMMENT '邮箱',
    user_level     STRING   COMMENT '用户等级',
    birthday       STRING   COMMENT '生日',
    gender         STRING   COMMENT '性别',
    province_id    STRING   COMMENT '所在省份id',
    start_date     STRING   COMMENT '拉链生效日期',
    end_date       STRING   COMMENT '拉链失效日期 9999-12-31为当前有效'
) COMMENT '用户维度拉链表'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dim.dim_item_sku_info (
    sku_id            STRING   COMMENT 'skuId',
    sku_name          STRING   COMMENT 'sku名称',
    spu_id            STRING   COMMENT 'spuId',
    price             DECIMAL(16,2) COMMENT '售价',
    tm_id             STRING   COMMENT '品牌id',
    tm_name           STRING   COMMENT '品牌名称',
    category1_id      STRING   COMMENT '一级类目id',
    category1_name    STRING   COMMENT '一级类目名称',
    category2_id      STRING   COMMENT '二级类目id',
    category2_name    STRING   COMMENT '二级类目名称',
    category3_id      STRING   COMMENT '三级类目id',
    category3_name    STRING   COMMENT '三级类目名称',
    temperature_layer STRING   COMMENT '温层',
    shelf_life_days   INT      COMMENT '保质期天数',
    sale_type         STRING   COMMENT '售卖方式',
    weight            DECIMAL(10,2) COMMENT '重量(克)'
) COMMENT 'SKU维度'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dim.dim_item_spu_info (
    spu_id        STRING   COMMENT 'spuId',
    spu_name      STRING   COMMENT 'spu名称',
    description   STRING   COMMENT '描述',
    category3_id  STRING   COMMENT '三级类目id',
    tm_id         STRING   COMMENT '品牌id'
) COMMENT 'SPU维度'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dim.dim_item_category (
    category3_id    STRING   COMMENT '三级类目id',
    category3_name  STRING   COMMENT '三级类目名称',
    category2_id    STRING   COMMENT '二级类目id',
    category2_name  STRING   COMMENT '二级类目名称',
    category1_id    STRING   COMMENT '一级类目id',
    category1_name  STRING   COMMENT '一级类目名称'
) COMMENT '类目维度(三级拍平)'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dim.dim_user_province (
    province_id    STRING   COMMENT '省份id',
    province_name  STRING   COMMENT '省份名称',
    city_id        STRING   COMMENT '城市id',
    city_name      STRING   COMMENT '城市名称',
    region_id      STRING   COMMENT '区域id',
    region_name    STRING   COMMENT '区域名称'
) COMMENT '地区维度'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dim.dim_wms_warehouse (
    warehouse_id      STRING   COMMENT '前置仓id',
    warehouse_name    STRING   COMMENT '仓名称',
    city_id           STRING   COMMENT '城市id',
    city_name         STRING   COMMENT '城市名称',
    address           STRING   COMMENT '仓地址',
    area_sqm          DECIMAL(10,2) COMMENT '面积(平方米)',
    service_radius_km DECIMAL(6,2) COMMENT '服务半径(公里)',
    open_date         STRING   COMMENT '开业日期',
    status            STRING   COMMENT '状态'
) COMMENT '前置仓维度'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dim.dim_mk_coupon_info (
    coupon_id         STRING   COMMENT '优惠券id',
    coupon_name       STRING   COMMENT '优惠券名称',
    coupon_type       STRING   COMMENT '类型',
    condition_amount  DECIMAL(16,2) COMMENT '使用门槛',
    benefit_amount    DECIMAL(16,2) COMMENT '优惠金额',
    start_time        STRING   COMMENT '生效时间',
    end_time          STRING   COMMENT '失效时间'
) COMMENT '优惠券维度'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ============================================================================
-- 三、DWD 层（11 张）
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_trade_order_detail_inc (
    order_id              STRING   COMMENT '订单id',
    sku_id                STRING   COMMENT 'skuId',
    user_id               STRING   COMMENT '用户id',
    warehouse_id          STRING   COMMENT '前置仓id',
    warehouse_name        STRING   COMMENT '仓名称',
    city_id               STRING   COMMENT '城市id',
    province_id           STRING   COMMENT '省份id',
    delivery_slot_id      STRING   COMMENT '配送时段id',
    sku_name              STRING   COMMENT 'sku名称',
    category1_id          STRING   COMMENT '一级类目id',
    category1_name        STRING   COMMENT '一级类目名称',
    category2_id          STRING   COMMENT '二级类目id',
    category3_id          STRING   COMMENT '三级类目id',
    tm_id                 STRING   COMMENT '品牌id',
    temperature_layer     STRING   COMMENT '温层',
    sale_type             STRING   COMMENT '售卖方式',
    order_price           DECIMAL(16,2) COMMENT '下单单价',
    sku_num               INT      COMMENT '数量',
    split_total_amount    DECIMAL(16,2) COMMENT '分摊总金额',
    split_activity_amount DECIMAL(16,2) COMMENT '分摊活动优惠',
    split_coupon_amount   DECIMAL(16,2) COMMENT '分摊优惠券',
    order_status          STRING   COMMENT '订单状态',
    create_time           STRING   COMMENT '下单时间',
    etl_time              STRING   COMMENT 'ETL时间',
    src                   STRING   COMMENT '数据来源'
) COMMENT '下单明细事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_trade_pay_detail_suc_inc (
    order_id              STRING   COMMENT '订单id',
    sku_id                STRING   COMMENT 'skuId',
    user_id               STRING   COMMENT '用户id',
    warehouse_id          STRING   COMMENT '前置仓id',
    warehouse_name        STRING   COMMENT '仓名称',
    city_id               STRING   COMMENT '城市id',
    province_id           STRING   COMMENT '省份id',
    category1_id          STRING   COMMENT '一级类目id',
    category2_id          STRING   COMMENT '二级类目id',
    category3_id          STRING   COMMENT '三级类目id',
    tm_id                 STRING   COMMENT '品牌id',
    temperature_layer     STRING   COMMENT '温层',
    payment_type          STRING   COMMENT '支付方式',
    sku_num               INT      COMMENT '数量',
    split_total_amount    DECIMAL(16,2) COMMENT '分摊金额',
    pay_amount            DECIMAL(16,2) COMMENT '实付金额',
    order_time            STRING   COMMENT '下单时间',
    payment_time          STRING   COMMENT '支付时间',
    etl_time              STRING   COMMENT 'ETL时间',
    src                   STRING   COMMENT '数据来源'
) COMMENT '支付成功明细事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_trade_cart_add_inc (
    id            STRING   COMMENT '购物车id',
    user_id       STRING   COMMENT '用户id',
    sku_id        STRING   COMMENT 'skuId',
    warehouse_id  STRING   COMMENT '前置仓id',
    cart_price    DECIMAL(16,2) COMMENT '加购价格',
    sku_num       INT      COMMENT '数量',
    create_time   STRING   COMMENT '加购时间',
    etl_time      STRING   COMMENT 'ETL时间'
) COMMENT '加购事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_trade_refund_inc (
    refund_id          STRING   COMMENT '退款id',
    order_id           STRING   COMMENT '订单id',
    sku_id             STRING   COMMENT 'skuId',
    user_id            STRING   COMMENT '用户id',
    warehouse_id       STRING   COMMENT '前置仓id',
    category1_id       STRING   COMMENT '一级类目id',
    refund_type        STRING   COMMENT '退款类型',
    refund_reason_type STRING   COMMENT '退款原因: 1缺货 2品质 3超时 4用户取消',
    refund_amount      DECIMAL(16,2) COMMENT '退款金额',
    refund_status      STRING   COMMENT '退款状态',
    create_time        STRING   COMMENT '申请时间',
    callback_time      STRING   COMMENT '完成时间',
    etl_time           STRING   COMMENT 'ETL时间'
) COMMENT '退款事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_fulfill_delivery_inc (
    order_id            STRING   COMMENT '订单id',
    user_id             STRING   COMMENT '用户id',
    warehouse_id        STRING   COMMENT '前置仓id',
    warehouse_name      STRING   COMMENT '仓名称',
    city_id             STRING   COMMENT '城市id',
    delivery_slot_id    STRING   COMMENT '配送时段id',
    order_time          STRING   COMMENT '下单时间',
    outbound_time       STRING   COMMENT '出库时间',
    sign_time           STRING   COMMENT '签收时间',
    pick_duration_min   BIGINT   COMMENT '拣货时长(分钟)',
    deliver_duration_min BIGINT  COMMENT '配送时长(分钟)',
    total_duration_min  BIGINT   COMMENT '全链路时长(分钟)',
    is_timeout          STRING   COMMENT '是否超时 1是0否',
    rider_id            STRING   COMMENT '骑手id',
    etl_time            STRING   COMMENT 'ETL时间'
) COMMENT '履约配送事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_inventory_sku_1d (
    warehouse_id      STRING   COMMENT '前置仓id',
    sku_id            STRING   COMMENT 'skuId',
    category1_id      STRING   COMMENT '一级类目id',
    temperature_layer STRING   COMMENT '温层',
    begin_stock_qty   INT      COMMENT '期初库存',
    end_stock_qty     INT      COMMENT '期末库存',
    in_qty            INT      COMMENT '当日入库量',
    out_qty           INT      COMMENT '当日出库量',
    stock_amount      DECIMAL(16,2) COMMENT '期末库存金额',
    is_sold_out       STRING   COMMENT '是否售罄 1是0否',
    is_out_of_stock   STRING   COMMENT '是否缺货(低于安全库存) 1是0否',
    etl_time          STRING   COMMENT 'ETL时间'
) COMMENT '库存周期快照事实(仓+SKU+日)'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_traffic_page_view_inc (
    mid           STRING   COMMENT '设备id',
    user_id       STRING   COMMENT '用户id',
    is_new        STRING   COMMENT '是否新用户',
    channel       STRING   COMMENT '渠道',
    page_id       STRING   COMMENT '页面id',
    during_time   BIGINT   COMMENT '停留时长(ms)',
    item_id       STRING   COMMENT '商品id',
    source_type   STRING   COMMENT '来源类型',
    last_page_id  STRING   COMMENT '上一页id',
    warehouse_id  STRING   COMMENT '命中前置仓id',
    ts            BIGINT   COMMENT '事件时间戳',
    etl_time      STRING   COMMENT 'ETL时间'
) COMMENT '页面浏览事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_wms_purchase_inc (
    purchase_id     STRING   COMMENT '入库单id',
    warehouse_id    STRING   COMMENT '前置仓id',
    sku_id          STRING   COMMENT 'skuId',
    category1_id    STRING   COMMENT '一级类目id',
    purchase_qty    INT      COMMENT '入库数量',
    purchase_amount DECIMAL(16,2) COMMENT '入库金额',
    supplier_name   STRING   COMMENT '供应商',
    batch_no        STRING   COMMENT '批次号',
    expire_date     STRING   COMMENT '到期日期',
    inbound_time    STRING   COMMENT '入库时间',
    etl_time        STRING   COMMENT 'ETL时间'
) COMMENT '采购入库事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_trade_order_cancel_inc (
    order_id      STRING   COMMENT '订单id',
    user_id       STRING   COMMENT '用户id',
    warehouse_id  STRING   COMMENT '前置仓id',
    cancel_reason STRING   COMMENT '取消原因',
    create_time   STRING   COMMENT '取消时间',
    etl_time      STRING   COMMENT 'ETL时间'
) COMMENT '取消订单事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_user_login_inc (
    user_id     STRING   COMMENT '用户id',
    ip          STRING   COMMENT '登录ip',
    login_type  STRING   COMMENT '登录类型',
    create_time STRING   COMMENT '登录时间',
    etl_time    STRING   COMMENT 'ETL时间'
) COMMENT '登录事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_item_favor_inc (
    id          STRING   COMMENT '收藏id',
    user_id     STRING   COMMENT '用户id',
    sku_id      STRING   COMMENT 'skuId',
    create_time STRING   COMMENT '收藏时间',
    etl_time    STRING   COMMENT 'ETL时间'
) COMMENT '收藏事实'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- 脏数据隔离表
CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_dirty_log (
    source_table  STRING   COMMENT '来源表',
    dirty_type    STRING   COMMENT '脏数据类型: null_pk/negative_amount/missing_sku',
    record_key    STRING   COMMENT '记录主键',
    raw_content   STRING   COMMENT '原始内容摘要',
    etl_time      STRING   COMMENT 'ETL时间'
) COMMENT 'DWD脏数据隔离表'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ============================================================================
-- 四、DWS 层（9 张）
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_dws.dws_trade_user_sku_order_1d (
    user_id             STRING   COMMENT '用户id',
    sku_id              STRING   COMMENT 'skuId',
    sku_name            STRING   COMMENT 'sku名称',
    category1_id        STRING   COMMENT '一级类目id',
    order_count_1d      BIGINT   COMMENT '下单次数',
    order_num_1d        BIGINT   COMMENT '下单件数',
    order_amount_1d     DECIMAL(16,2) COMMENT '下单金额'
) COMMENT '用户-SKU粒度1日下单汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_trade_user_order_1d (
    user_id              STRING   COMMENT '用户id',
    order_count_1d       BIGINT   COMMENT '下单次数',
    order_num_1d         BIGINT   COMMENT '下单件数',
    order_amount_1d      DECIMAL(16,2) COMMENT '下单金额',
    order_cancel_count_1d BIGINT  COMMENT '取消次数',
    order_refund_count_1d BIGINT  COMMENT '退款次数'
) COMMENT '用户粒度1日下单汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_trade_user_payment_1d (
    user_id              STRING   COMMENT '用户id',
    payment_count_1d     BIGINT   COMMENT '支付次数',
    payment_num_1d       BIGINT   COMMENT '支付件数',
    payment_amount_1d    DECIMAL(16,2) COMMENT '支付金额',
    refund_amount_1d     DECIMAL(16,2) COMMENT '退款金额',
    net_amount_1d        DECIMAL(16,2) COMMENT '净金额'
) COMMENT '用户粒度1日支付汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_traffic_session_page_view_1d (
    session_id       STRING   COMMENT '会话id',
    mid              STRING   COMMENT '设备id',
    user_id          STRING   COMMENT '用户id',
    is_new           STRING   COMMENT '是否新用户',
    channel          STRING   COMMENT '渠道',
    page_view_count  BIGINT   COMMENT '浏览页面数',
    during_time_sum  BIGINT   COMMENT '总停留时长(ms)',
    session_start    STRING   COMMENT '会话开始时间'
) COMMENT '会话粒度1日浏览汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_fulfill_warehouse_1d (
    warehouse_id          STRING   COMMENT '前置仓id',
    warehouse_name        STRING   COMMENT '仓名称',
    city_id               STRING   COMMENT '城市id',
    order_count_1d        BIGINT   COMMENT '订单数',
    sign_count_1d         BIGINT   COMMENT '签收订单数',
    avg_pick_duration_1d  DECIMAL(10,2) COMMENT '平均拣货时长(分钟)',
    avg_deliver_duration_1d DECIMAL(10,2) COMMENT '平均配送时长(分钟)',
    avg_total_duration_1d DECIMAL(10,2) COMMENT '平均全链路时长(分钟)',
    p90_total_duration_1d DECIMAL(10,2) COMMENT 'P90全链路时长(分钟)',
    timeout_count_1d      BIGINT   COMMENT '超时订单数',
    timeout_rate_1d       DECIMAL(10,4) COMMENT '超时率'
) COMMENT '仓粒度1日履约汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_inventory_sku_warehouse_1d (
    warehouse_id       STRING   COMMENT '前置仓id',
    sku_id             STRING   COMMENT 'skuId',
    category1_id       STRING   COMMENT '一级类目id',
    temperature_layer  STRING   COMMENT '温层',
    begin_stock_qty    INT      COMMENT '期初库存',
    end_stock_qty      INT      COMMENT '期末库存',
    in_qty             INT      COMMENT '入库量',
    out_qty            INT      COMMENT '出库量',
    stock_amount       DECIMAL(16,2) COMMENT '库存金额',
    avg_stock_amount   DECIMAL(16,2) COMMENT '平均库存金额',
    is_sold_out        STRING   COMMENT '是否售罄',
    is_out_of_stock    STRING   COMMENT '是否缺货'
) COMMENT '仓-SKU粒度1日库存汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_trade_user_sku_order_nd (
    user_id              STRING   COMMENT '用户id',
    sku_id               STRING   COMMENT 'skuId',
    sku_name             STRING   COMMENT 'sku名称',
    order_count_7d       BIGINT   COMMENT '近7日下单次数',
    order_num_7d         BIGINT   COMMENT '近7日下单件数',
    order_amount_7d      DECIMAL(16,2) COMMENT '近7日下单金额',
    order_count_30d      BIGINT   COMMENT '近30日下单次数',
    order_num_30d        BIGINT   COMMENT '近30日下单件数',
    order_amount_30d     DECIMAL(16,2) COMMENT '近30日下单金额'
) COMMENT '用户-SKU粒度近n日下单汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_trade_user_order_td (
    user_id            STRING   COMMENT '用户id',
    order_date_first   STRING   COMMENT '首次下单日期',
    order_date_last    STRING   COMMENT '末次下单日期',
    order_count_td     BIGINT   COMMENT '累计下单次数',
    order_amount_td    DECIMAL(16,2) COMMENT '累计下单金额'
) COMMENT '用户粒度历史累计下单汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_dws.dws_user_login_td (
    user_id           STRING   COMMENT '用户id',
    login_date_first  STRING   COMMENT '首次登录日期',
    login_date_last   STRING   COMMENT '末次登录日期',
    login_count_td    BIGINT   COMMENT '累计登录次数'
) COMMENT '用户粒度历史累计登录汇总'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ============================================================================
-- 五、ADS 层（9 张）
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_ads.ads_trade_gmv_dt (
    warehouse_id      STRING   COMMENT '前置仓id',
    warehouse_name    STRING   COMMENT '仓名称',
    city_id           STRING   COMMENT '城市id',
    category1_id      STRING   COMMENT '一级类目id',
    category1_name    STRING   COMMENT '一级类目名称',
    payment_user_count BIGINT  COMMENT '支付用户数',
    payment_order_count BIGINT COMMENT '支付订单数',
    gmv_amount        DECIMAL(16,2) COMMENT '支付GMV',
    refund_amount     DECIMAL(16,2) COMMENT '退款金额',
    net_gmv_amount    DECIMAL(16,2) COMMENT '净GMV',
    avg_order_amount  DECIMAL(16,2) COMMENT '客单价'
) COMMENT '分仓分类目GMV日报'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_fulfill_timeliness_dt (
    warehouse_id          STRING   COMMENT '前置仓id',
    warehouse_name        STRING   COMMENT '仓名称',
    city_id               STRING   COMMENT '城市id',
    sign_order_count      BIGINT   COMMENT '签收订单数',
    avg_total_duration    DECIMAL(10,2) COMMENT '平均全链路时长(分钟)',
    p50_total_duration    DECIMAL(10,2) COMMENT 'P50全链路时长(分钟)',
    p90_total_duration    DECIMAL(10,2) COMMENT 'P90全链路时长(分钟)',
    timeout_order_count   BIGINT   COMMENT '超时订单数',
    timeout_rate          DECIMAL(10,4) COMMENT '超时率',
    on_time_rate          DECIMAL(10,4) COMMENT '准时率'
) COMMENT '履约时效日报'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_inventory_turnover_dt (
    warehouse_id        STRING   COMMENT '前置仓id',
    warehouse_name      STRING   COMMENT '仓名称',
    category1_id        STRING   COMMENT '一级类目id',
    category1_name      STRING   COMMENT '一级类目名称',
    sku_count           BIGINT   COMMENT '在售SKU数',
    sold_out_sku_count  BIGINT   COMMENT '售罄SKU数',
    out_of_stock_sku_count BIGINT COMMENT '缺货SKU数',
    sold_out_rate       DECIMAL(10,4) COMMENT '售罄率',
    out_of_stock_rate   DECIMAL(10,4) COMMENT '缺货率',
    avg_stock_amount    DECIMAL(16,2) COMMENT '平均库存金额',
    out_amount          DECIMAL(16,2) COMMENT '出库金额',
    turnover_days       DECIMAL(10,2) COMMENT '库存周转天数'
) COMMENT '库存周转与售罄日报'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_loss_rate_dt (
    warehouse_id      STRING   COMMENT '前置仓id',
    category1_id      STRING   COMMENT '一级类目id',
    category1_name    STRING   COMMENT '一级类目名称',
    inbound_amount    DECIMAL(16,2) COMMENT '入库金额',
    scrap_amount      DECIMAL(16,2) COMMENT '报废金额',
    loss_rate         DECIMAL(10,4) COMMENT '损耗率'
) COMMENT '损耗率日报'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_trade_funnel_dt (
    warehouse_id      STRING   COMMENT '前置仓id',
    view_user_count   BIGINT   COMMENT '浏览用户数',
    cart_user_count   BIGINT   COMMENT '加购用户数',
    order_user_count  BIGINT   COMMENT '下单用户数',
    pay_user_count    BIGINT   COMMENT '支付用户数',
    view_to_cart_rate DECIMAL(10,4) COMMENT '浏览到加购转化率',
    cart_to_order_rate DECIMAL(10,4) COMMENT '加购到下单转化率',
    order_to_pay_rate DECIMAL(10,4) COMMENT '下单到支付转化率'
) COMMENT '转化漏斗日报'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_user_retention (
    user_type          STRING   COMMENT '用户类型: new新增/old留存/back回流',
    new_user_count     BIGINT   COMMENT '当日新增用户数',
    retention_1d_count BIGINT   COMMENT '1日留存数',
    retention_7d_count BIGINT   COMMENT '7日留存数',
    retention_1d_rate  DECIMAL(10,4) COMMENT '1日留存率',
    retention_7d_rate  DECIMAL(10,4) COMMENT '7日留存率',
    back_user_count    BIGINT   COMMENT '回流用户数'
) COMMENT '用户留存与回流'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_trade_refund_rate (
    warehouse_id       STRING   COMMENT '前置仓id',
    category1_id       STRING   COMMENT '一级类目id',
    refund_reason_type STRING   COMMENT '退款原因: 1缺货 2品质 3超时 4用户取消',
    refund_count       BIGINT   COMMENT '退款笔数',
    refund_amount      DECIMAL(16,2) COMMENT '退款金额',
    refund_rate        DECIMAL(10,4) COMMENT '退款率'
) COMMENT '退款率分析(按原因)'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_item_category_top (
    category1_id      STRING   COMMENT '一级类目id',
    category1_name    STRING   COMMENT '一级类目名称',
    sku_id            STRING   COMMENT 'skuId',
    sku_name          STRING   COMMENT 'sku名称',
    order_count       BIGINT   COMMENT '下单次数',
    order_amount      DECIMAL(16,2) COMMENT '下单金额',
    rank_no           INT      COMMENT '排名'
) COMMENT '品类销售TopN'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

CREATE TABLE IF NOT EXISTS fresh_ads.ads_warehouse_performance (
    warehouse_id       STRING   COMMENT '前置仓id',
    warehouse_name     STRING   COMMENT '仓名称',
    city_id            STRING   COMMENT '城市id',
    order_count        BIGINT   COMMENT '订单数',
    gmv_amount         DECIMAL(16,2) COMMENT 'GMV',
    avg_order_amount   DECIMAL(16,2) COMMENT '客单价',
    timeout_rate       DECIMAL(10,4) COMMENT '超时率',
    out_of_stock_rate  DECIMAL(10,4) COMMENT '缺货率',
    loss_rate          DECIMAL(10,4) COMMENT '损耗率',
    turnover_days      DECIMAL(10,2) COMMENT '库存周转天数',
    performance_score  DECIMAL(10,2) COMMENT '综合评分'
) COMMENT '前置仓经营看板'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');

-- ============================================================================
-- 六、数据质量结果表
-- ============================================================================

CREATE TABLE IF NOT EXISTS fresh_dwd.dwd_data_quality_log (
    check_id      STRING   COMMENT '检查项id',
    table_name    STRING   COMMENT '被检表',
    check_type    STRING   COMMENT '检查类型: row_count/null_rate/duplicate/enum/range',
    check_rule    STRING   COMMENT '规则描述',
    expect_value  STRING   COMMENT '期望值',
    actual_value  STRING   COMMENT '实际值',
    is_pass       STRING   COMMENT '是否通过 1通过0失败',
    etl_time      STRING   COMMENT '检查时间'
) COMMENT '数据质量检查结果'
PARTITIONED BY (dt STRING)
STORED AS ORC TBLPROPERTIES ('orc.compress'='SNAPPY');
