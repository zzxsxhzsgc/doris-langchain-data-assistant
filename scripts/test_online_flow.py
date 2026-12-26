#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证在线流程：意图识别 -> 表/字段走 MySQL 模糊匹配（表查询附带上下游血缘），指标口径走 Doris 向量检索 + RAG，
数据查询走 Text-to-SQL（生成 SQL -> 只读校验 -> MySQL 示例数仓执行）+ 对话历史。

用法（在项目根目录的终端里）：
    python scripts/test_online_flow.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # 保证能 import 到项目根目录的模块

import config  # noqa: F401  触发 .env 加载
from config import BASE_DIR  # noqa: E402
from datasource import search_by_column, search_by_table, search_by_table_lineage  # noqa: E402
from intent_recognition import execute as intent_execute, parse_intent  # noqa: E402
from text_to_sql import extract_sql, is_safe_select, run_sql  # noqa: E402

TEST_USER = "online_test_user"
HISTORY_FILE = os.path.join(str(BASE_DIR), "data", "chat_history", f"{TEST_USER}.json")


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    # ---------- 1. 单元级：意图输出解析 ----------
    cases = [
        ("表信息查询:dwd_trade_pay_detail_suc_inc", ("表信息查询", "dwd_trade_pay_detail_suc_inc")),
        ("列信息查询：gmv_amount", ("列信息查询", "gmv_amount")),
        ("指标定义查询:支付GMV与净GMV", ("指标定义查询", "支付GMV与净GMV")),
        ("数据查询:最近7天每天GMV", ("数据查询", "最近7天每天GMV")),
    ]
    parsed = [parse_intent(raw) for raw, _ in cases]
    check("parse_intent 能正确解析「意图类型:关键词」", all(p == want for p, (_, want) in zip(parsed, cases)), parsed)

    # ---------- 2. 单元级：MySQL 元数据模糊匹配（不经过大模型） ----------
    rows = search_by_table("dwd_trade_pay_detail_suc_inc") or []
    check(
        "search_by_table 命中 dwd_trade_pay_detail_suc_inc（支付成功明细事实）",
        any(r["table_name"] == "dwd_trade_pay_detail_suc_inc" and "支付成功" in (r.get("comment") or "") for r in rows),
        [(r["table_name"], r["comment"]) for r in rows][:3],
    )

    rows = search_by_column("gmv_amount") or []
    check(
        "search_by_column 命中 gmv_amount 且描述含『GMV』",
        any(r["column_name"] == "gmv_amount" and "GMV" in (r.get("column_desc") or "") for r in rows),
        [(r["table_name"], r["column_name"], r["column_desc"]) for r in rows][:3],
    )

    lineage_rows = search_by_table_lineage("dwd_trade_pay_detail_suc_inc") or []
    check(
        "search_by_table_lineage 命中 dwd_trade_pay_detail_suc_inc 的上游和下游",
        any(
            r["target_table_name"] == "dwd_trade_pay_detail_suc_inc"
            and r["source_table_name"] == "ods_trade_payment_info_inc"
            for r in lineage_rows
        )
        and any(
            r["source_table_name"] == "dwd_trade_pay_detail_suc_inc"
            and r["target_table_name"] == "dws_trade_user_payment_1d"
            for r in lineage_rows
        ),
        [(r["source_table_name"], r["target_table_name"]) for r in lineage_rows][:6],
    )

    # ---------- 2.5 单元级：Text-to-SQL 解析与只读安全校验（不经过大模型/数据库） ----------
    sql = extract_sql("```sql\nSELECT COUNT(*) AS c FROM fresh_ads.ads_trade_gmv_dt;\n```")
    check(
        "extract_sql 能从 ```sql 代码块提取 SQL 并去掉结尾分号",
        sql == "SELECT COUNT(*) AS c FROM fresh_ads.ads_trade_gmv_dt",
        sql,
    )
    safes = (
        is_safe_select("SELECT SUM(gmv_amount) FROM fresh_ads.ads_trade_gmv_dt"),
        is_safe_select("WITH t AS (SELECT 1 AS x) SELECT * FROM t"),
        is_safe_select("DELETE FROM fresh_ads.ads_trade_gmv_dt"),
        is_safe_select("SELECT 1; DROP TABLE fresh_ads.ads_trade_gmv_dt"),
    )
    check(
        "is_safe_select：允许 SELECT/WITH，拒绝 DELETE 与多语句",
        safes == (True, True, False, False),
        safes,
    )

    # ---------- 2.6 示例数仓数据校验（直接执行 SQL，不经过大模型） ----------
    cols, data_rows = run_sql(
        "SELECT ROUND(SUM(gmv_amount), 2) AS gmv_7d FROM fresh_ads.ads_trade_gmv_dt "
        "WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt), INTERVAL 6 DAY) "
        "AND (SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt)"
    )
    check(
        "示例数仓 fresh_ads.ads_trade_gmv_dt 近7天（12-13~12-19）GMV 合计为 124360.76",
        bool(data_rows) and float(data_rows[0][0]) == 124360.76,
        data_rows,
    )

    # ---------- 3. 端到端：经过意图识别走完整链路 ----------
    if os.path.exists(HISTORY_FILE):
        os.remove(HISTORY_FILE)  # 清掉上一轮测试历史，保证从空历史开始

    answer_table = intent_execute("dwd_trade_pay_detail_suc_inc 这张表是做什么的？", TEST_USER) or ""
    print("【表查询回答节选】", answer_table[:120].replace("\n", " "))
    check("表查询链路：回答提到『支付成功』", "支付成功" in answer_table, answer_table[:50].replace("\n", " "))

    answer_lineage = intent_execute("dwd_trade_pay_detail_suc_inc 的上游表和下游表分别是什么？", TEST_USER) or ""
    print("【表血缘回答节选】", answer_lineage[:120].replace("\n", " "))
    ok_lineage = "ods_trade_payment_info_inc" in answer_lineage and "dws_trade_user_payment_1d" in answer_lineage
    check(
        "表血缘链路：回答提到上游 ods_trade_payment_info_inc 与下游 dws_trade_user_payment_1d",
        ok_lineage,
        answer_lineage[:50].replace("\n", " "),
    )

    answer_col = intent_execute("gmv_amount 字段是什么含义？", TEST_USER) or ""
    print("【字段查询回答节选】", answer_col[:120].replace("\n", " "))
    ok_col = "GMV" in answer_col.upper()
    check("字段查询链路：回答说明 gmv_amount 是支付 GMV", ok_col, answer_col[:50].replace("\n", " "))

    answer_doc = intent_execute("支付GMV的指标口径是什么？", TEST_USER) or ""
    print("【指标口径回答节选】", answer_doc[:120].replace("\n", " "))
    ok_doc = "GMV" in answer_doc.upper() and any(
        k in answer_doc for k in ["SUM", "sum", "gmv_amount", "SQL", "sql", "SELECT", "select"]
    )
    check("指标口径链路（Doris 向量检索 + RAG）：回答含 GMV 指标定义与计算逻辑", ok_doc, answer_doc[:50].replace("\n", " "))

    answer_data = intent_execute("最近7天每天GMV是多少？", TEST_USER) or ""
    print("【数据查询回答节选】", answer_data[:120].replace("\n", " "))
    ok_data = "SELECT" in answer_data.upper() and ("20725.16" in answer_data or "2026-12-19" in answer_data)
    check(
        "数据查询链路（Text-to-SQL 执行 fresh_ads）：回答含 SQL 且结果含 12-19 的 GMV",
        ok_data,
        answer_data[:50].replace("\n", " "),
    )

    # 省略式追问：意图识别要结合对话历史，仍走数据查询，而不是掉进兜底话术
    answer_followup = intent_execute("那昨天呢", TEST_USER) or ""
    print("【上下文追问回答节选】", answer_followup[:120].replace("\n", " "))
    ok_followup = "SELECT" in answer_followup.upper() and "抱歉" not in answer_followup
    check("上下文追问（那昨天呢）：仍走数据查询链路并返回 SQL 结果", ok_followup, answer_followup[:50].replace("\n", " "))

    answer_other = intent_execute("今天天气怎么样", TEST_USER) or ""
    print("【其他意图回答节选】", answer_other[:120].replace("\n", " "))
    check("其他意图：返回引导话术（含『抱歉』）", "抱歉" in answer_other, answer_other[:50].replace("\n", " "))

    # ---------- 4. 对话历史文件已落盘 ----------
    check("对话历史已写入 data/chat_history/online_test_user.json", os.path.exists(HISTORY_FILE), HISTORY_FILE)

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：在线流程正常（意图识别 / MySQL 元数据匹配 / 表血缘 / Doris 向量检索 / Text-to-SQL 数据查询 / RAG / 对话历史）。")
        return 0
    print(f"有 {checks.count(False)} 项未通过，请把上面的输出发给助手。")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"[ERROR] {type(e).__name__}: {e}")
        print("请把这段报错发给助手。")
        sys.exit(1)
