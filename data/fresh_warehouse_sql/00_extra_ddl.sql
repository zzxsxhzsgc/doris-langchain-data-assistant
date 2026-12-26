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

