#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把生鲜前置仓数仓 ADS 层 9 张表 × 31 天的 TSV 数据导入 MySQL fresh_ads 库。

数据来源：data/fresh_ads_raw/<table>__<dt>.tsv（279 个文件，2026-11-19 ~ 2026-12-19，共 14,871 行）
表结构：fresh_ads_schema.ADS_TABLES（列名/类型/注释/索引）

用法（项目根目录）：
    python scripts/load_fresh_ads.py
"""
import argparse
import csv
import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import mysql.connector  # noqa: E402

import config  # noqa: F401,E402  触发 .env 加载
from config import BASE_DIR, DB_CONFIG_WAREHOUSE  # noqa: E402
from fresh_ads_schema import ADS_TABLES, create_table_sql  # noqa: E402

RAW_DIR = os.path.join(str(BASE_DIR), "data", "fresh_ads_raw")
DEFAULT_DB = "fresh_ads"


def read_tsv(path, table_name, expected_cols):
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter="\t")
        header = next(reader)
        cols = [h.split(".", 1)[1] if "." in h else h for h in header]
        if cols != expected_cols:
            raise ValueError(
                f"{os.path.basename(path)} 表头与 {table_name} 定义不一致\n"
                f"  文件: {cols}\n  定义: {expected_cols}"
            )
        rows = []
        for raw in reader:
            if not raw:
                continue
            if len(raw) != len(cols):
                raise ValueError(f"{os.path.basename(path)} 列数不一致: {len(raw)} != {len(cols)}")
            rows.append(tuple(None if (v == "" or v.upper() == "NULL") else v for v in raw))
        return rows


def main():
    parser = argparse.ArgumentParser(description="导入生鲜数仓 ADS TSV -> MySQL fresh_ads 库")
    parser.add_argument("--raw-dir", default=RAW_DIR)
    parser.add_argument("--database", default=DEFAULT_DB)
    args = parser.parse_args()

    conn = mysql.connector.connect(charset="utf8mb4", **DB_CONFIG_WAREHOUSE)
    try:
        cur = conn.cursor()
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{args.database}` DEFAULT CHARACTER SET utf8mb4"
        )
        conn.database = args.database

        total = 0
        summary = []
        for table_name, spec in ADS_TABLES.items():
            expected_cols = [c[0] for c in spec["columns"]]
            files = sorted(glob.glob(os.path.join(args.raw_dir, f"{table_name}__*.tsv")))
            if not files:
                raise FileNotFoundError(f"没有找到 {table_name} 的 TSV 文件（目录 {args.raw_dir}）")

            cur.execute(f"DROP TABLE IF EXISTS `{table_name}`")
            cur.execute(create_table_sql(table_name))

            rows = []
            for path in files:
                rows.extend(read_tsv(path, table_name, expected_cols))
            placeholders = ",".join(["%s"] * len(expected_cols))
            col_sql = ",".join(f"`{c}`" for c in expected_cols)
            cur.executemany(
                f"INSERT INTO `{table_name}` ({col_sql}) VALUES ({placeholders})", rows
            )
            conn.commit()
            total += len(rows)
            summary.append((table_name, len(files), len(rows)))

        print(f"数据库 {args.database} 导入完成，共 {total} 行：")
        for table_name, nfiles, nrows in summary:
            print(f"  {table_name:<28} {nfiles:>2} 天  {nrows:>5} 行")

        # 简单校验
        cur.execute("SELECT MIN(dt), MAX(dt), COUNT(DISTINCT dt) FROM ads_trade_gmv_dt")
        print("日期范围校验（ads_trade_gmv_dt）:", cur.fetchone())
        cur.execute("SELECT COUNT(*), ROUND(SUM(gmv_amount), 2) FROM ads_trade_gmv_dt")
        print("GMV 表总行数 / 总 GMV:", cur.fetchone())
        cur.execute("SELECT COUNT(*) FROM ads_trade_funnel_dt WHERE warehouse_id IS NULL")
        print("漏斗表汇总行（warehouse_id IS NULL）:", cur.fetchone())
        cur.close()
    finally:
        conn.close()


if __name__ == "__main__":
    main()
