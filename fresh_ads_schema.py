# -*- coding: utf-8 -*-
"""生鲜前置仓数仓 ADS 层 9 张报表的 MySQL 表结构定义（单一数据源）。

用途：
  - scripts/load_fresh_ads.py 用它建 fresh_ads 库的 9 张表并灌入 BI 导出的 31 天 TSV
  - text_to_sql.py 用它生成发给大模型的 MySQL DDL（WAREHOUSE_DDL）

数据来源：生鲜前置仓离线数仓（Hive fresh_ads 层）导出的
    data/fresh_ads_raw/<table>__<dt>.tsv（2026-11-19 ~ 2026-12-19，共 31 天）
"""

ADS_TABLES = {
    "ads_trade_gmv_dt": {
        "comment": "分仓分类目GMV日报（粒度：仓×一级类目×日；GMV 按支付时间归日，退款不回冲，另列净 GMV）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id"),
            ("warehouse_name", "VARCHAR(64)", "仓名称"),
            ("city_id", "VARCHAR(16)", "城市id"),
            ("category1_id", "VARCHAR(16)", "一级类目id"),
            ("category1_name", "VARCHAR(64)", "一级类目名称"),
            ("payment_user_count", "BIGINT", "支付用户数"),
            ("payment_order_count", "BIGINT", "支付订单数"),
            ("gmv_amount", "DECIMAL(16,2)", "支付GMV（元）= 支付成功订单金额合计，退款不回冲"),
            ("refund_amount", "DECIMAL(16,2)", "退款金额（元）"),
            ("net_gmv_amount", "DECIMAL(16,2)", "净GMV（元）= 支付GMV - 退款金额"),
            ("avg_order_amount", "DECIMAL(16,2)", "客单价（元）"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [
            ("idx_gmv_wh_dt", "warehouse_id, dt"),
            ("idx_gmv_cat_dt", "category1_id, dt"),
        ],
    },
    "ads_fulfill_timeliness_dt": {
        "comment": "履约时效日报（粒度：仓×日；P50/P90 为当日仓级分位时长，业务看 P90 不看均值）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id"),
            ("warehouse_name", "VARCHAR(64)", "仓名称"),
            ("city_id", "VARCHAR(16)", "城市id"),
            ("sign_order_count", "BIGINT", "签收订单数"),
            ("avg_total_duration", "DECIMAL(10,2)", "平均全链路时长(分钟)"),
            ("p50_total_duration", "DECIMAL(10,2)", "P50全链路时长(分钟)"),
            ("p90_total_duration", "DECIMAL(10,2)", "P90全链路时长(分钟)"),
            ("timeout_order_count", "BIGINT", "超时订单数"),
            ("timeout_rate", "DECIMAL(10,4)", "超时率"),
            ("on_time_rate", "DECIMAL(10,4)", "准时率 = 1 - 超时订单数 / 签收订单数"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_ful_wh_dt", "warehouse_id, dt")],
    },
    "ads_inventory_turnover_dt": {
        "comment": "库存周转与售罄日报（粒度：仓×一级类目×日）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id"),
            ("warehouse_name", "VARCHAR(64)", "仓名称"),
            ("category1_id", "VARCHAR(16)", "一级类目id"),
            ("category1_name", "VARCHAR(64)", "一级类目名称"),
            ("sku_count", "BIGINT", "在售SKU数"),
            ("sold_out_sku_count", "BIGINT", "售罄SKU数"),
            ("out_of_stock_sku_count", "BIGINT", "缺货SKU数"),
            ("sold_out_rate", "DECIMAL(10,4)", "售罄率"),
            ("out_of_stock_rate", "DECIMAL(10,4)", "缺货率"),
            ("avg_stock_amount", "DECIMAL(16,2)", "平均库存金额（元）"),
            ("out_amount", "DECIMAL(16,2)", "出库金额（元）"),
            ("turnover_days", "DECIMAL(10,2)", "库存周转天数"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [
            ("idx_inv_wh_dt", "warehouse_id, dt"),
            ("idx_inv_cat_dt", "category1_id, dt"),
        ],
    },
    "ads_loss_rate_dt": {
        "comment": "损耗率日报（粒度：仓×一级类目×日；只算临期/破损/品质报废，不含盘亏）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id"),
            ("category1_id", "VARCHAR(16)", "一级类目id"),
            ("category1_name", "VARCHAR(64)", "一级类目名称"),
            ("inbound_amount", "DECIMAL(16,2)", "入库金额（元）"),
            ("scrap_amount", "DECIMAL(16,2)", "报废金额（元）"),
            ("loss_rate", "DECIMAL(10,4)", "损耗率 = 报废金额 / 入库金额"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_loss_wh_dt", "warehouse_id, dt")],
    },
    "ads_trade_funnel_dt": {
        "comment": "转化漏斗日报（粒度：仓×日；warehouse_id 为 NULL 的行是当日汇总行，明细分析时过滤 warehouse_id IS NOT NULL）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id（NULL 表示汇总行）"),
            ("view_user_count", "BIGINT", "浏览用户数"),
            ("cart_user_count", "BIGINT", "加购用户数"),
            ("order_user_count", "BIGINT", "下单用户数"),
            ("pay_user_count", "BIGINT", "支付用户数"),
            ("view_to_cart_rate", "DECIMAL(10,4)", "浏览到加购转化率"),
            ("cart_to_order_rate", "DECIMAL(10,4)", "加购到下单转化率"),
            ("order_to_pay_rate", "DECIMAL(10,4)", "下单到支付转化率"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_fun_wh_dt", "warehouse_id, dt")],
    },
    "ads_user_retention": {
        "comment": "用户留存与回流日报（粒度：用户类型×日；user_type='all' 为全量用户行）",
        "columns": [
            ("user_type", "VARCHAR(16)", "用户类型: all 全量"),
            ("new_user_count", "BIGINT", "当日新增用户数"),
            ("retention_1d_count", "BIGINT", "1日留存数"),
            ("retention_7d_count", "BIGINT", "7日留存数"),
            ("retention_1d_rate", "DECIMAL(10,4)", "1日留存率"),
            ("retention_7d_rate", "DECIMAL(10,4)", "7日留存率"),
            ("back_user_count", "BIGINT", "回流用户数"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_ret_type_dt", "user_type, dt")],
    },
    "ads_trade_refund_rate": {
        "comment": "退款率分析（按原因；粒度：仓×一级类目×退款原因×日；退款原因: 1缺货 2品质 3超时 4用户取消）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id"),
            ("category1_id", "VARCHAR(16)", "一级类目id"),
            ("refund_reason_type", "VARCHAR(8)", "退款原因: 1缺货 2品质 3超时 4用户取消"),
            ("refund_count", "BIGINT", "退款笔数"),
            ("refund_amount", "DECIMAL(16,2)", "退款金额（元）"),
            ("refund_rate", "DECIMAL(10,4)", "退款率"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_ref_wh_dt", "warehouse_id, dt")],
    },
    "ads_item_category_top": {
        "comment": "品类销售TopN（粒度：一级类目×SKU×日；rank_no 为 ADS 已用 row_number 取出的类目内 Top10 排名）",
        "columns": [
            ("category1_id", "VARCHAR(16)", "一级类目id"),
            ("category1_name", "VARCHAR(64)", "一级类目名称"),
            ("sku_id", "VARCHAR(32)", "skuId"),
            ("sku_name", "VARCHAR(128)", "sku名称"),
            ("order_count", "BIGINT", "下单次数"),
            ("order_amount", "DECIMAL(16,2)", "下单金额（元）"),
            ("rank_no", "INT", "类目内排名（1 为第一）"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_top_cat_dt", "category1_id, dt")],
    },
    "ads_warehouse_performance": {
        "comment": "前置仓经营看板（粒度：仓×日；综合评分 = 40×准时 + 30×(1-缺货) + 30×(1-损耗)，满分 100）",
        "columns": [
            ("warehouse_id", "VARCHAR(32)", "前置仓id"),
            ("warehouse_name", "VARCHAR(64)", "仓名称"),
            ("city_id", "VARCHAR(16)", "城市id"),
            ("order_count", "BIGINT", "订单数"),
            ("gmv_amount", "DECIMAL(16,2)", "GMV（元）"),
            ("avg_order_amount", "DECIMAL(16,2)", "客单价（元）"),
            ("timeout_rate", "DECIMAL(10,4)", "超时率"),
            ("out_of_stock_rate", "DECIMAL(10,4)", "缺货率"),
            ("loss_rate", "DECIMAL(10,4)", "损耗率"),
            ("turnover_days", "DECIMAL(10,2)", "库存周转天数"),
            ("performance_score", "DECIMAL(10,2)", "综合评分（满分 100）"),
            ("dt", "DATE", "业务日期（数据范围 2026-11-19 ~ 2026-12-19）"),
        ],
        "indexes": [("idx_perf_wh_dt", "warehouse_id, dt")],
    },
}


def _esc(text):
    """SQL 单引号字符串转义（注释里含 'all' 这类单引号）"""
    return str(text).replace("'", "''")


def create_table_sql(table_name, with_indexes=True):
    """生成 MySQL 建表语句（用于 fresh_ads 库）"""
    spec = ADS_TABLES[table_name]
    lines = [
        f"  `{col}` {ctype} COMMENT '{_esc(comment)}'" for col, ctype, comment in spec["columns"]
    ]
    if with_indexes:
        for idx_name, idx_cols in spec.get("indexes", []):
            lines.append(f"  INDEX `{idx_name}` ({idx_cols})")
    body = ",\n".join(lines)
    return (
        f"CREATE TABLE IF NOT EXISTS `{table_name}` (\n{body}\n) "
        f"ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='{_esc(spec['comment'])}'"
    )


def ddl_for_prompt():
    """给 Text-to-SQL prompt 用的 9 张表 DDL（带注释，不带索引）"""
    parts = []
    for table_name, spec in ADS_TABLES.items():
        cols = ",\n".join(
            f"  `{col}` {ctype} COMMENT '{_esc(comment)}'" for col, ctype, comment in spec["columns"]
        )
        parts.append(
            f"CREATE TABLE `fresh_ads`.`{table_name}` (\n{cols}\n) "
            f"COMMENT='{_esc(spec['comment'])}';"
        )
    return "\n\n".join(parts)
