#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""初始化 Doris：执行 sql/01_create_doris_vector_table.sql，并校验建库建表结果。

用法（在项目根目录的终端里）：
    python scripts/init_doris.py
"""
import os
import sys

import mysql.connector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # 保证能 import 到项目根目录的 config.py

from config import DORIS_CONFIG  # noqa: E402

SQL_FILE = os.path.join(ROOT, "sql", "01_create_doris_vector_table.sql")
DB_NAME = DORIS_CONFIG["database"]


def get_value(row, key):
    """从字典行里按字段名取值（不区分大小写）。"""
    for k, v in row.items():
        if k.lower() == key.lower():
            return v
    return None


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    cfg = dict(DORIS_CONFIG)
    cfg.pop("database", None)  # 库可能还没建，连接时先不指定 database
    print(f"连接 Doris FE: {cfg['host']}:{cfg['port']} (user={cfg['user']})")
    conn = mysql.connector.connect(**cfg)
    cur = conn.cursor(dictionary=True)

    # 1) 执行建库 + 建表 SQL（文件里按分号拆成多条）
    with open(SQL_FILE, encoding="utf-8") as f:
        statements = [s.strip() for s in f.read().split(";") if s.strip()]
    for stmt in statements:
        cur.execute(stmt)
        print("已执行: " + " ".join(stmt.split())[:70] + " ...")

    # 2) 校验 FE：存活 + 版本
    cur.execute("SHOW FRONTENDS")
    frontends = cur.fetchall()
    check("FE 存活", bool(frontends) and bool(get_value(frontends[0], "Alive")),
          f"Alive={get_value(frontends[0], 'Alive') if frontends else '无 FE'}")
    fe_version = str(get_value(frontends[0], "Version") or "") if frontends else ""
    check("FE 版本为 4.0.x", "4.0" in fe_version, fe_version or "未取到 Version 列")

    # 3) 校验 BE 存活
    cur.execute("SHOW BACKENDS")
    backends = cur.fetchall()
    be_alive = get_value(backends[0], "Alive") if backends else None
    check("BE 存活", bool(backends) and bool(be_alive), f"Alive={be_alive}")

    # 4) 校验表已建出来
    cur.execute("USE " + DB_NAME)
    cur.execute("SHOW TABLES")
    tables = [list(r.values())[0] for r in cur.fetchall()]
    check(f"{DB_NAME} 中存在 doris_vector_table", "doris_vector_table" in tables, tables)

    # 5) 校验建表语句里带 ANN 索引（dim=512 / hnsw / l2_distance）
    cur.execute("SHOW CREATE TABLE doris_vector_table")
    ddl_rows = cur.fetchall()
    ddl = str(list(ddl_rows[0].values())[1]) if ddl_rows and len(ddl_rows[0]) > 1 else str(ddl_rows)
    ddl_lower = ddl.lower()
    check("索引类型为 ANN", "using ann" in ddl_lower)
    check("向量维度 dim=512", "512" in ddl)
    check("索引算法 hnsw", "hnsw" in ddl_lower)
    check("距离度量 l2_distance", "l2_distance" in ddl_lower)

    # 6) 打印索引信息供核对
    cur.execute("SHOW INDEX FROM doris_vector_table")
    print("SHOW INDEX 结果:")
    for r in cur.fetchall():
        print("   ", {k: r[k] for k in list(r.keys())[:8]})

    cur.close()
    conn.close()

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：Doris 向量表初始化成功。")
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
