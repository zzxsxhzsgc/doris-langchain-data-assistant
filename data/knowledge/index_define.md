# 数据指标口径定义（index_define）

本文档收录生鲜前置仓数仓 ADS 层的核心经营指标口径，供数据智能助手检索与回答使用。
数据来源：fresh_ads 库 9 张 ADS 报表（2026-11-19 ~ 2026-12-19，共 31 天）。

## 支付GMV与净GMV

- 指标名称：支付GMV（gmv）、净GMV（net_gmv）
- 业务含义：支付GMV 是统计周期内支付成功订单的金额合计，衡量交易规模；净GMV = 支付GMV - 退款金额，反映扣除退款后的实际成交规模。
- 统计对象：支付成功订单，按支付时间归日；退款不回冲 GMV，另列净 GMV。
- 时间口径：自然日，按业务日期 dt；"最近 7 天"以表内最大 dt 为基准向前取 7 天（dt 范围 2026-11-19 ~ 2026-12-19）。
- 数据来源：fresh_ads.ads_trade_gmv_dt（分仓分类目 GMV 日报，粒度：仓×一级类目×日）；仓级 GMV 也可用 fresh_ads.ads_warehouse_performance.gmv_amount。
- 计算逻辑（SQL 示例）：

```sql
SELECT dt, ROUND(SUM(gmv_amount), 2) AS gmv, ROUND(SUM(net_gmv_amount), 2) AS net_gmv
FROM fresh_ads.ads_trade_gmv_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt)
GROUP BY dt ORDER BY dt;
```

- 注意事项：按仓汇总 GMV 用 ads_warehouse_performance 或按仓聚合 ads_trade_gmv_dt；支付用户数/支付订单数按类目加总会重复计数（同一订单可跨类目），跨类目汇总时不要直接 SUM 订单数。

## 履约时效P90与准时率

- 指标名称：履约 P90 时长、准时率
- 业务含义：履约时效是订单从支付到签收的全链路时长，业务看 P90 分位时长而非平均值；准时率是签收订单中未超时的比例。
- 统计对象：签收订单；P90 为仓级当日全链路时长的 90 分位（分钟）；准时率 = 1 - 超时订单数 / 签收订单数。
- 时间口径：自然日，按业务日期 dt；多天汇总时 P90 需按签收单量加权：SUM(p90_total_duration × sign_order_count) / SUM(sign_order_count)。
- 数据来源：fresh_ads.ads_fulfill_timeliness_dt（履约时效日报，粒度：仓×日）。
- 计算逻辑（SQL 示例）：

```sql
SELECT warehouse_name,
       ROUND(SUM(p90_total_duration * sign_order_count) / SUM(sign_order_count), 2) AS p90_weighted,
       ROUND(1 - SUM(timeout_order_count) / SUM(sign_order_count), 4) AS on_time_rate
FROM fresh_ads.ads_fulfill_timeliness_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_fulfill_timeliness_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_fulfill_timeliness_dt)
GROUP BY warehouse_id, warehouse_name ORDER BY p90_weighted DESC;
```

- 注意事项：P90 不能直接 AVG(p90_total_duration)；仓级准时率也可用 ads_warehouse_performance 的超时率换算（准时率 = 1 - timeout_rate）。

## 缺货率与售罄率

- 指标名称：缺货率、售罄率
- 业务含义：缺货率衡量在售 SKU 中处于缺货状态的比例，反映供给满足能力；售罄率衡量 SKU 卖空的比例。
- 统计对象：在售 SKU 数、缺货 SKU 数、售罄 SKU 数；缺货率 = SUM(缺货SKU数) / SUM(在售SKU数)，售罄率 = SUM(售罄SKU数) / SUM(在售SKU数)。
- 时间口径：自然日，按业务日期 dt；多天或跨类目汇总时先分别求和再相除，不能对行级比率直接 AVG。
- 数据来源：fresh_ads.ads_inventory_turnover_dt（库存周转与售罄日报，粒度：仓×一级类目×日）；仓级指标可用 fresh_ads.ads_warehouse_performance.out_of_stock_rate。
- 计算逻辑（SQL 示例）：

```sql
SELECT warehouse_name,
       ROUND(SUM(out_of_stock_sku_count) / NULLIF(SUM(sku_count), 0), 4) AS out_of_stock_rate
FROM fresh_ads.ads_inventory_turnover_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_inventory_turnover_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_inventory_turnover_dt)
GROUP BY warehouse_id, warehouse_name ORDER BY out_of_stock_rate DESC;
```

- 注意事项：分母是在售 SKU 数（sku_count），不是 SKU 行数；按品类看时按 category1_id/category1_name 分组。

## 损耗率

- 指标名称：损耗率（loss_rate）
- 业务含义：损耗率衡量生鲜从入库到出库过程中因临期、破损、品质问题报废的金额占比，是生鲜毛利的核心影响因素。
- 统计对象：报废金额 / 入库金额；只统计临期、破损、品质报废（scrap_reason ≠ 4 盘点亏损），不含盘亏。
- 时间口径：自然日，按业务日期 dt；多天汇总先分别求 SUM 再相除：SUM(scrap_amount) / SUM(inbound_amount)。
- 数据来源：fresh_ads.ads_loss_rate_dt（损耗率日报，粒度：仓×一级类目×日）；仓级损耗率可用 fresh_ads.ads_warehouse_performance.loss_rate。
- 计算逻辑（SQL 示例）：

```sql
SELECT category1_name,
       ROUND(SUM(scrap_amount) / NULLIF(SUM(inbound_amount), 0), 4) AS loss_rate
FROM fresh_ads.ads_loss_rate_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_loss_rate_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_loss_rate_dt)
GROUP BY category1_id, category1_name ORDER BY loss_rate DESC;
```

- 注意事项：不能对行级 loss_rate 直接 AVG；ads_loss_rate_dt 没有仓名字段，需要仓名时用 warehouse_id 关联 ads_warehouse_performance 或 ads_fulfill_timeliness_dt（按 warehouse_id + dt）。

## 库存周转天数

- 指标名称：库存周转天数（turnover_days）
- 业务含义：库存周转天数衡量平均库存金额支撑多少天的出库金额，天数越小周转越快，生鲜行业对周转非常敏感。
- 统计对象：平均库存金额与出库金额；周转天数 = SUM(avg_stock_amount) / SUM(out_amount)（数据按日粒度，口径等价于"平均库存可供出库的天数"，与 ADS 报表字段一致）。
- 时间口径：自然日，按业务日期 dt；多天或跨类目汇总时先 SUM 再相除。
- 数据来源：fresh_ads.ads_inventory_turnover_dt（库存周转与售罄日报，粒度：仓×一级类目×日）；仓级周转天数可用 fresh_ads.ads_warehouse_performance.turnover_days。
- 计算逻辑（SQL 示例）：

```sql
SELECT warehouse_name,
       ROUND(SUM(avg_stock_amount) / NULLIF(SUM(out_amount), 0), 2) AS turnover_days
FROM fresh_ads.ads_inventory_turnover_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_inventory_turnover_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_inventory_turnover_dt)
GROUP BY warehouse_id, warehouse_name ORDER BY turnover_days DESC;
```

- 注意事项：不要直接 AVG(turnover_days)；跨类目/跨仓汇总用金额加权，即 SUM 分子 / SUM 分母。

## 前置仓综合评分

- 指标名称：前置仓综合评分（performance_score）
- 业务含义：对前置仓履约、缺货、损耗三项经营能力的综合打分，用于横向对比各仓经营质量。
- 统计对象：单仓单日综合评分 = 40 × 准时率 + 30 × (1 - 缺货率) + 30 × (1 - 损耗率)，满分 100。
- 时间口径：自然日，按业务日期 dt；多天看板用 AVG(performance_score) 求平均分，跨仓排名按平均分降序。
- 数据来源：fresh_ads.ads_warehouse_performance（前置仓经营看板，粒度：仓×日；同时含 order_count、gmv_amount、avg_order_amount、timeout_rate、out_of_stock_rate、loss_rate、turnover_days 等字段）。
- 计算逻辑（SQL 示例）：

```sql
SELECT warehouse_name, ROUND(AVG(performance_score), 2) AS avg_score
FROM fresh_ads.ads_warehouse_performance
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_warehouse_performance), INTERVAL 29 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_warehouse_performance)
GROUP BY warehouse_id, warehouse_name ORDER BY avg_score DESC;
```

- 注意事项：该表是仓级汇总表（不是类目粒度），从这张表取 GMV、客单价、超时率、缺货率、损耗率、周转天数时不要再用类目表重复计算。
