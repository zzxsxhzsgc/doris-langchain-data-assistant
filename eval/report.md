# AI 助手评测基线报告

- 生成时间：2026-12-26 18:39:14
- 评测集：`eval/questions.jsonl`，共 25 题
- 整体意图准确率：**100.0%**
- Text-to-SQL：首次生成 Valid SQL 率 **100.0%**，（含报错自修正一次）Valid SQL 率 **100.0%**，Execution Accuracy **100.0%**，自修正成功 1 题

## 分类结果

| 类别 | 题数 | 意图准确率 | 任务成功率 | 平均耗时(s) |
|---|---|---|---|---|
| 找表 | 6 | 100.0% | 100.0% | 0.44 |
| 找字段 | 4 | 100.0% | 100.0% | 0.34 |
| 指标口径 | 4 | 100.0% | 100.0% | 0.66 |
| 数据查询 | 10 | 100.0% | 100.0% | 1.67 |
| 其他 | 1 | 100.0% | 100.0% | 0.27 |

## 逐题结果

| ID | 类别 | 问题 | 期望意图 | 预测意图 | 意图 | 任务 | 耗时(s) | 备注 |
|---|---|---|---|---|---|---|---|---|
| T01 | 找表 | dwd_trade_pay_detail_suc_inc 这张表是做什么的？ | table | table | OK | OK | 0.54 |  |
| T02 | 找表 | ads_trade_gmv_dt 表里有哪些字段？ | table | table | OK | OK | 0.36 |  |
| T03 | 找表 | dwd_inventory_sku_1d 是什么表？ | table | table | OK | OK | 0.41 |  |
| T04 | 找表 | ads_fulfill_timeliness_dt 这张表说明一下 | table | table | OK | OK | 0.41 |  |
| T05 | 找表 | dws_trade_user_payment_1d 表的上下游是什么？ | table | table | OK | OK | 0.51 |  |
| T06 | 找表 | ods_wms_scrap_info_inc 表是做什么的？ | table | table | OK | OK | 0.42 |  |
| C01 | 找字段 | gmv_amount 字段是什么含义？ | column | column | OK | OK | 0.4 |  |
| C02 | 找字段 | out_of_stock_rate 字段是什么意思？ | column | column | OK | OK | 0.44 |  |
| C03 | 找字段 | p90_total_duration 字段的含义 | column | column | OK | OK | 0.24 |  |
| C04 | 找字段 | net_gmv_amount 这个字段怎么理解？ | column | column | OK | OK | 0.28 |  |
| M01 | 指标口径 | 支付GMV的指标口径是什么？ | document | document | OK | OK | 0.62 |  |
| M02 | 指标口径 | 履约P90和准时率怎么算？ | document | document | OK | OK | 0.66 |  |
| M03 | 指标口径 | 损耗率的定义是什么？ | document | document | OK | OK | 0.7 |  |
| M04 | 指标口径 | 前置仓综合评分怎么计算？ | document | document | OK | OK | 0.65 |  |
| D01 | 数据查询 | 最近7天每天GMV是多少？ | data | data | OK | OK | 1.33 |  |
| D02 | 数据查询 | 最近7天各仓GMV排名前5 | data | data | OK | OK | 3.48 |  |
| D03 | 数据查询 | 最近7天履约P90时长最长的3个仓 | data | data | OK | OK | 1.8 |  |
| D04 | 数据查询 | 最近7天准时率最低的3个仓 | data | data | OK | OK | 1.61 |  |
| D05 | 数据查询 | 最近7天各品类损耗率排名前5 | data | data | OK | OK | 1.32 |  |
| D06 | 数据查询 | 最近7天各仓缺货率最高的3个仓 | data | data | OK | OK | 1.49 |  |
| D07 | 数据查询 | 最近30天各仓平均综合评分排名前3 | data | data | OK | OK | 1.33 |  |
| D08 | 数据查询 | 最近7天库存周转天数最长的是哪个仓？ | data | data | OK | OK | 1.67 |  |
| D09 | 数据查询 | 最近7天哪个一级类目的GMV最高？ | data | data | OK | OK | 1.34 |  |
| D10 | 数据查询 | 最近30天全站GMV和净GMV合计是多少？ | data | data | OK | OK | 1.33 |  |
| O01 | 其他 | 今天天气怎么样 | default | default | OK | OK | 0.27 |  |

## 评测口径说明

- 意图准确率：与在线链路相同的 qwen-flash 意图识别 prompt 与解析函数（不带对话历史）。
- 找表 / 找字段：按识别出的关键词构造检索上下文，检查期望表名/字段名是否出现。
- 指标口径：问题向量化后在 Doris 做 ANN 检索取 top-3，检查是否命中期望的指标标题。
- 数据查询：与在线链路相同的 Text-to-SQL 生成、只读校验、执行报错回灌模型修正一次后再执行；结果集与 golden SQL 结果比较（顺序无关、数值容差 0.011、生成结果多出的尾列截断后再比）。
- 时延为每题调用耗时（不含 golden SQL 执行），受网络与模型波动影响，仅供参考。
