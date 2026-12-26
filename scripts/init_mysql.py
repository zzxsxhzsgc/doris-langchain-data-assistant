#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""初始化 MySQL：建 business_db / data_metadata / dwd / dws 四个库、9 张表，
灌入元数据样例数据与旧示例数仓数据。

注意：生鲜数仓元数据与 fresh_ads 数据由下面两个脚本另行导入（见 README「从零启动步骤」）：
    python scripts/sync_metadata_from_sql.py   # 62 张表真实元数据 + 79 条表级血缘
    python scripts/load_fresh_ads.py           # 9 张 ADS 表 × 31 天（14,871 行）-> fresh_ads 库

用法（在项目根目录的终端里）：
    python scripts/init_mysql.py
"""
import os
import sys

import mysql.connector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # 保证能 import 到项目根目录的 config.py

from config import DB_CONFIG_META  # noqa: E402

SQL_FILES = [
    os.path.join(ROOT, "sql", "02_mysql_schema.sql"),
    os.path.join(ROOT, "sql", "03_mysql_warehouse_data.sql"),
]

EXPECTED_TABLES = {
    "business_db": ["users", "user_conversations", "file_uploads"],
    "data_metadata": [
        "ods_meta_table_info_dd",
        "ods_meta_columns_info_dd",
        "ods_meta_table_lineage_dd",
    ],
    "dwd": ["dwd_user_login_di", "dwd_payment_fact_di"],
    "dws": ["dws_user_behavior_1d"],
}
SEED_COUNT = {
    "dwd.dwd_user_login_di": 24,
    "dws.dws_user_behavior_1d": 27,
    "dwd.dwd_payment_fact_di": 15,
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
    for sql_file in SQL_FILES:
        print(f"执行 SQL 文件: {os.path.basename(sql_file)}")
        with open(sql_file, encoding="utf-8") as f:
            statements = [s.strip() for s in f.read().split(";") if s.strip()]
        for stmt in statements:
            cur.execute(stmt)
            head = " ".join(stmt.split())
            print("已执行: " + head[:70] + (" ..." if len(head) > 70 else ""))
    conn.commit()

    # 2) 校验：四个库、9 张表都存在
    cur.execute("SHOW DATABASES")
    dbs = [list(r.values())[0] for r in cur.fetchall()]
    for db, tables in EXPECTED_TABLES.items():
        check(f"库 {db} 存在", db in dbs)
        cur.execute(f"SHOW TABLES FROM `{db}`")
        got = [list(r.values())[0] for r in cur.fetchall()]
        for t in tables:
            check(f"表 {db}.{t} 存在", t in got, "" if t in got else f"现有表: {got}")

    # 3) 校验：元数据表非空、旧示例数仓表行数符合预期
    for full_name in [
        "data_metadata.ods_meta_table_info_dd",
        "data_metadata.ods_meta_columns_info_dd",
        "data_metadata.ods_meta_table_lineage_dd",
    ]:
        cur.execute(f"SELECT COUNT(*) AS c FROM {full_name}")
        got = cur.fetchone()["c"]
        check(f"{full_name} 非空（如为 10 行样例，请再运行 sync_metadata_from_sql.py）", got >= 1, f"实际 {got} 行")
    for full_name, want in SEED_COUNT.items():
        cur.execute(f"SELECT COUNT(*) AS c FROM {full_name}")
        got = cur.fetchone()["c"]
        check(f"{full_name} 有 {want} 行样例数据", got == want, f"实际 {got} 行")
    print("提示：如尚未导入生鲜数仓数据，请依次运行：")
    print("    python scripts/sync_metadata_from_sql.py")
    print("    python scripts/load_fresh_ads.py")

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
