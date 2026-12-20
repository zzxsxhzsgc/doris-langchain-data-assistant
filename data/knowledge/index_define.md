# 数据指标口径定义（index_define）

本文档收录数据仓库核心指标的业务定义与计算口径，供数据智能助手检索与回答使用。

## 近7天用户总数

- 指标名称：近7天用户总数
- 业务含义：统计最近 7 天（含当日）内发生过登录行为的去重用户数量，用于衡量短期用户活跃规模。
- 统计对象：登录用户，按 user_id 去重。
- 时间口径：自然日，范围为 T-6 日（含）到 T 日（含），以登录日期 login_date 为准。
- 数据来源：hive_prod.dwd.dwd_user_login_di（用户每日登录事实表）。
- 计算逻辑（SQL 示例）：

```sql
SELECT COUNT(DISTINCT user_id) AS user_cnt_7d
FROM dwd.dwd_user_login_di
WHERE login_date BETWEEN DATE_SUB(CURRENT_DATE(), 6) AND CURRENT_DATE();
```

- 注意事项：同一用户 7 天内多次登录只计 1 人；该指标反映登录行为，不等于全站活跃用户数。

## 最近30天活跃用户总数

- 指标名称：最近30天活跃用户总数
- 业务含义：统计最近 30 天内产生过任意有效行为（浏览、点击、登录等）的去重用户数量，反映月度活跃用户规模（MAU）。
- 统计对象：活跃用户，按 user_id 去重。
- 时间口径：自然日，范围为 T-29 日（含）到 T 日（含），以统计日期 stat_date 为准。
- 数据来源：hive_prod.dws.dws_user_behavior_1d（用户日行为宽表）。
- 计算逻辑（SQL 示例）：

```sql
SELECT COUNT(DISTINCT user_id) AS active_user_cnt_30d
FROM dws.dws_user_behavior_1d
WHERE stat_date BETWEEN DATE_SUB(CURRENT_DATE(), 29) AND CURRENT_DATE()
  AND behavior_cnt > 0;
```

- 注意事项：只统计 behavior_cnt > 0 的用户；跨天多次行为按 user_id 去重。

## 日活跃用户数（DAU）

- 指标名称：日活跃用户数（DAU）
- 业务含义：统计当日产生过有效行为的去重用户数量，用于衡量单日活跃规模。
- 统计对象：活跃用户，按 user_id 去重。
- 时间口径：自然日，仅当日一天，以 stat_date 为准。
- 数据来源：hive_prod.dws.dws_user_behavior_1d（用户日行为宽表）。
- 计算逻辑（SQL 示例）：

```sql
SELECT COUNT(DISTINCT user_id) AS dau
FROM dws.dws_user_behavior_1d
WHERE stat_date = CURRENT_DATE()
  AND behavior_cnt > 0;
```

- 注意事项：DAU 与「最近30天活跃用户总数」的区别在于时间窗口不同，一个是单日，一个是滚动 30 天。

## 人均行为次数

- 指标名称：人均行为次数
- 业务含义：统计周期内平均每个活跃用户产生的行为次数，衡量用户活跃深度。
- 统计对象：活跃用户，按 user_id 去重。
- 时间口径：按统计日期 stat_date 取数，通常按日或按月汇总，需在查询中明确周期。
- 数据来源：hive_prod.dws.dws_user_behavior_1d（用户日行为宽表）。
- 计算逻辑（SQL 示例）：

```sql
SELECT SUM(behavior_cnt) / COUNT(DISTINCT user_id) AS avg_behavior_per_user
FROM dws.dws_user_behavior_1d
WHERE stat_date = CURRENT_DATE()
  AND behavior_cnt > 0;
```

- 注意事项：分子是行为总次数（含同一用户多次），分母是去重用户数；若某用户当日无行为则既不进分子也不进分母。

## 支付订单数

- 指标名称：支付订单数
- 业务含义：统计周期内支付成功（已支付）的订单数量，用于衡量交易规模。
- 统计对象：支付订单，按订单 id 去重计数。
- 时间口径：按支付时间统计，自然日；具体时间字段以支付事实表为准。
- 数据来源：hive_prod.dwd.dwd_payment_fact_di（支付事实表）。
- 计算逻辑（SQL 示例）：

```sql
SELECT COUNT(DISTINCT order_id) AS pay_order_cnt
FROM dwd.dwd_payment_fact_di
WHERE pay_date BETWEEN DATE_SUB(CURRENT_DATE(), 6) AND CURRENT_DATE()
  AND pay_status = 'SUCCESS';
```

- 注意事项：需过滤支付失败、已退款的订单；一笔订单多次支付尝试只计 1 单。

## 支付金额（GMV）

- 指标名称：支付金额（GMV）
- 业务含义：统计周期内支付成功订单的金额合计，用于衡量交易金额规模。
- 统计对象：支付成功订单的实付金额。
- 时间口径：按支付时间统计，自然日或按月汇总，需在查询中明确周期。
- 数据来源：hive_prod.dwd.dwd_payment_fact_di（支付事实表）、hive_prod.ads.ads_sales_report_dm（销售月报）。
- 计算逻辑（SQL 示例）：

```sql
SELECT SUM(pay_amount) AS gmv
FROM dwd.dwd_payment_fact_di
WHERE pay_date BETWEEN DATE_SUB(CURRENT_DATE(), 6) AND CURRENT_DATE()
  AND pay_status = 'SUCCESS';
```

- 注意事项：GMV 含未发货、未结算订单，口径上不等于实际收入；退款需按业务约定是否冲减。
