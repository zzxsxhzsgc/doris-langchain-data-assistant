#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""初始化 MySQL：建 business_db / data_metadata 两个库、6 张表，并灌入元数据样例数据。

用法（在项目根目录的终端里）：
    python scripts/init_mysql.py
"""
import os
import sys

import mysql.connector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # 保证能 import 到项目根目录的 config.py

from config import DB_CONFIG_META  # noqa: E402

SQL_FILE = os.path.join(ROOT, "sql", "02_mysql_schema.sql")

EXPECTED_TABLES = {
    "business_db": ["users", "user_conversations", "file_uploads"],
    "data_metadata": [
        "ods_meta_table_info_dd",
        "ods_meta_columns_info_dd",
        "ods_meta_table_lineage_dd",
    ],
}
SEED_COUNT = {
    "ods_meta_table_info_dd": 10,
    "ods_meta_columns_info_dd": 10,
    "ods_meta_table_lineage_dd": 10,
}


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    cfg = dict(DB_CONFIG_META)
    cfg.pop("database", None)  # 库还没建，先不指定 database
    print(f"连接 MySQL: {cfg['host']}:{cfg['port']} (user={cfg['user']})")
    conn = mysql.connector.connect(charset="utf8mb4", **cfg)
    cur = conn.cursor(dictionary=True)

    # 1) 执行建库 + 建表 + 灌样例数据 SQL（按分号拆成多条）
    with open(SQL_FILE, encoding="utf-8") as f:
        statements = [s.strip() for s in f.read().split(";") if s.strip()]
    for stmt in statements:
        cur.execute(stmt)
        head = " ".join(stmt.split())
        print("已执行: " + head[:70] + (" ..." if len(head) > 70 else ""))
    conn.commit()

    # 2) 校验：两个库、6 张表都存在
    cur.execute("SHOW DATABASES")
    dbs = [list(r.values())[0] for r in cur.fetchall()]
    for db, tables in EXPECTED_TABLES.items():
        check(f"库 {db} 存在", db in dbs)
        cur.execute(f"SHOW TABLES FROM `{db}`")
        got = [list(r.values())[0] for r in cur.fetchall()]
        for t in tables:
            check(f"表 {db}.{t} 存在", t in got, "" if t in got else f"现有表: {got}")

    # 3) 校验：三张元数据表各有 10 行样例数据
    for table, want in SEED_COUNT.items():
        cur.execute(f"SELECT COUNT(*) AS c FROM data_metadata.`{table}`")
        got = cur.fetchone()["c"]
        check(f"{table} 有 {want} 行样例数据", got == want, f"实际 {got} 行")

    # 4) 抽样打印中文，确认没有乱码
    cur.execute(
        "SELECT table_name, layer, comment FROM data_metadata.ods_meta_table_info_dd "
        "ORDER BY id LIMIT 3"
    )
    print("表信息样例:")
    for r in cur.fetchall():
        print("   ", r)

    cur.close()
    conn.close()

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：MySQL 初始化成功。")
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
