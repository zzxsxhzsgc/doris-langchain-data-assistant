#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析生鲜前置仓数仓的建表语句与 ETL SQL，生成元数据快照（表信息 / 字段信息 / 表级血缘）。

输入（均已复制进仓库，自包含）：
    data/fresh_warehouse_sql/01_ddl.sql        61 张表的 Hive DDL
    data/fresh_warehouse_sql/02_dwd_core.sql   DWD 核心事实表 INSERT
    data/fresh_warehouse_sql/03_dim.sql        DIM 维度表 INSERT
    data/fresh_warehouse_sql/04_dwd_rest.sql   其余 DWD INSERT
    data/fresh_warehouse_sql/05_dws.sql        DWS INSERT
    data/fresh_warehouse_sql/06_ads.sql        ADS INSERT

解析：sqlglot（dialect=hive）：
    - DDL  -> 61 张表 / 557 个普通字段 + 61 个分区字段 dt
    - INSERT OVERWRITE ... SELECT ... FROM/JOIN -> 表级血缘边（source -> target，一跳）
      （CTE 名不当作物理表；不解析合并重复版 04_SQL_剩余DWD_DWS_ADS.sql）

写入：MySQL data_metadata 三张全量表（先备份旧数据到 data/ 再整表替换为当天 dt 快照）：
    ods_meta_table_info_dd / ods_meta_columns_info_dd / ods_meta_table_lineage_dd

用法（项目根目录）：
    python scripts/sync_metadata_from_sql.py --dry-run   # 只解析打印统计，不写库
    python scripts/sync_metadata_from_sql.py             # 备份并写入 MySQL
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import sqlglot  # noqa: E402
from sqlglot import exp  # noqa: E402

import config  # noqa: F401,E402  触发 .env 加载
from config import BASE_DIR, DB_CONFIG_META  # noqa: E402

SQL_DIR = os.path.join(str(BASE_DIR), "data", "fresh_warehouse_sql")
DDL_FILES = ["01_ddl.sql", "00_extra_ddl.sql"]  # 00_extra_ddl.sql 是 04_1 里补充建表的 ods_wms_scrap_info_inc
DML_FILES = [
    "02_dwd_core.sql",
    "03_dim.sql",
    "04_dwd_rest.sql",
    "05_dws.sql",
    "06_ads.sql",
]
CATALOG = "hive_fresh"
CREATOR = "etl"
LAYER_MAP = {
    "fresh_ods": "ODS",
    "fresh_dim": "DIM",
    "fresh_dwd": "DWD",
    "fresh_dws": "DWS",
    "fresh_ads": "ADS",
}
DEFAULT_DATE = "2026-12-19"  # 替换 ${dt} 用，只用于让 sqlglot 能解析 SQL 结构


def layer_of(database):
    if database not in LAYER_MAP:
        raise ValueError(f"未知库名: {database}")
    return LAYER_MAP[database]


def _column_info(col_def):
    """ColumnDef -> (name, data_type, comment)"""
    name = col_def.name
    data_type = col_def.args["kind"].sql(dialect="hive").upper()
    comment = ""
    for constraint in col_def.args.get("constraints") or []:
        kind = constraint.args.get("kind")
        if isinstance(kind, exp.CommentColumnConstraint):
            comment = kind.this.name if hasattr(kind.this, "name") else str(kind.this)
            break
    return name, data_type, comment


def parse_ddl(path):
    """解析 DDL，返回 (tables, columns)。

    tables: [{database_name, table_name, layer, comment, storage_format, compress_format,
              is_partitioned, table_type, storage_location}]
    columns: [{database_name, table_name, column_name, data_type, column_desc, ordinal_position,
               is_partition_key}]
    """
    with open(path, encoding="utf-8") as f:
        text = f.read()

    tables, columns = [], []
    for stmt in sqlglot.parse(text, read="hive"):
        if not isinstance(stmt, exp.Create) or stmt.kind != "TABLE":
            continue
        schema = stmt.this
        if not isinstance(schema, exp.Schema):
            continue
        tgt = schema.this  # exp.Table
        database, table_name = tgt.db, tgt.name
        if not database:
            raise ValueError(f"DDL 表缺少库名: {table_name}")

        table_comment, storage_format, compress_format, location = "", "", "", None
        partition_cols = []
        external = False
        props = stmt.args.get("properties")
        for prop in (props.expressions if props else []):
            if isinstance(prop, exp.SchemaCommentProperty):
                table_comment = prop.this.name if hasattr(prop.this, "name") else str(prop.this)
            elif isinstance(prop, exp.PartitionedByProperty):
                part_schema = prop.this
                for pcol in (part_schema.expressions if isinstance(part_schema, exp.Schema) else []):
                    if isinstance(pcol, exp.ColumnDef):
                        partition_cols.append(_column_info(pcol))
            elif isinstance(prop, exp.FileFormatProperty):
                storage_format = str(prop.this).upper()
            elif isinstance(prop, exp.LocationProperty):
                location = str(prop.this)
            elif isinstance(prop, exp.Property):
                key = str(prop.this).strip("'\"")
                if key.lower() == "orc.compress":
                    compress_format = str(prop.args.get("value")).strip("'\"").lower()
            elif type(prop).__name__ == "ExternalProperty":
                external = True

        table_type = 2 if external else 1  # 1-内部表 2-外部表
        tables.append(
            {
                "database_name": database,
                "table_name": table_name,
                "layer": layer_of(database),
                "comment": table_comment,
                "storage_format": storage_format,
                "compress_format": compress_format,
                "is_partitioned": 1 if partition_cols else 0,
                "table_type": table_type,
                "storage_location": location,
            }
        )

        ordinal = 0
        for col_def in schema.expressions:
            if not isinstance(col_def, exp.ColumnDef):
                continue
            ordinal += 1
            name, data_type, comment = _column_info(col_def)
            columns.append(
                {
                    "database_name": database,
                    "table_name": table_name,
                    "column_name": name,
                    "data_type": data_type,
                    "column_desc": comment,
                    "ordinal_position": ordinal,
                    "is_partition_key": 0,
                }
            )
        for pname, ptype, pcomment in partition_cols:
            ordinal += 1
            columns.append(
                {
                    "database_name": database,
                    "table_name": table_name,
                    "column_name": pname,
                    "data_type": ptype,
                    "column_desc": pcomment or "分区字段：业务日期",
                    "ordinal_position": ordinal,
                    "is_partition_key": 1,
                }
            )
    return tables, columns


def parse_lineage(paths):
    """解析 INSERT OVERWRITE ... SELECT ... FROM/JOIN，返回 (edges, stats)。

    edges: set of (source_db, source_table, target_db, target_table)
    """
    edges = set()
    stats = {"statements": 0, "parsed": 0, "failed": []}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            text = f.read().replace("${dt}", DEFAULT_DATE)
        # 去掉整行注释，再按分号切语句
        text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--"))
        for raw in text.split(";"):
            stmt_text = raw.strip()
            if not re.search(r"INSERT\s+OVERWRITE", stmt_text, flags=re.I):
                continue
            stats["statements"] += 1
            try:
                ast = sqlglot.parse_one(stmt_text, read="hive")
            except Exception as exc:  # noqa: BLE001
                stats["failed"].append((os.path.basename(path), str(exc).splitlines()[0][:200]))
                continue
            ins = ast if isinstance(ast, exp.Insert) else ast.find(exp.Insert)
            if ins is None:
                stats["failed"].append((os.path.basename(path), "未找到 INSERT 节点"))
                continue
            tgt = ins.this
            tgt_table = tgt.this if isinstance(tgt, exp.Schema) else tgt
            if not isinstance(tgt_table, exp.Table) or not tgt_table.db:
                stats["failed"].append((os.path.basename(path), f"INSERT 目标无法识别: {str(tgt)[:80]}"))
                continue
            tgt_key = (tgt_table.db, tgt_table.name)
            cte_names = {cte.alias_or_name for cte in ast.find_all(exp.CTE)}
            for table in ast.find_all(exp.Table):
                if table is tgt_table:
                    continue
                tname = table.name
                if not tname or tname in cte_names:
                    continue
                if not table.db:
                    stats["failed"].append((os.path.basename(path), f"源表缺少库名: {tname}"))
                    continue
                src_key = (table.db, tname)
                if src_key == tgt_key:
                    continue
                edges.add((src_key[0], src_key[1], tgt_key[0], tgt_key[1]))
            stats["parsed"] += 1
    return edges, stats


def json_default(obj):
    if isinstance(obj, (dt.datetime, dt.date)):
        return obj.isoformat(sep=" ")
    try:
        from decimal import Decimal

        if isinstance(obj, Decimal):
            return float(obj)
    except ImportError:
        pass
    return str(obj)


def backup_tables(conn, tables, dt_str):
    """把三张元数据表当前内容备份到 data/metadata_backup_<dt>_<ts>.json"""
    backup = {}
    cur = conn.cursor(dictionary=True)
    for table in tables:
        cur.execute(f"SELECT * FROM `{table}`")
        backup[table] = cur.fetchall()
    cur.close()
    os.makedirs(os.path.join(str(BASE_DIR), "data"), exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(str(BASE_DIR), "data", f"metadata_backup_{dt_str}_{ts}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(backup, f, ensure_ascii=False, indent=1, default=json_default)
    return path


def write_to_mysql(tables_meta, columns_meta, edges, dt_str):
    import mysql.connector

    conn = mysql.connector.connect(charset="utf8mb4", **DB_CONFIG_META)
    try:
        backup_path = backup_tables(
            conn,
            ["ods_meta_table_info_dd", "ods_meta_columns_info_dd", "ods_meta_table_lineage_dd"],
            dt_str,
        )
        print(f"已备份旧元数据: {backup_path}")

        cur = conn.cursor()
        for table in [
            "ods_meta_table_info_dd",
            "ods_meta_columns_info_dd",
            "ods_meta_table_lineage_dd",
        ]:
            cur.execute(f"DELETE FROM `{table}`")

        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        table_rows = []
        for i, t in enumerate(tables_meta, start=1):
            table_rows.append(
                (
                    i,
                    CATALOG,
                    t["database_name"],
                    t["table_name"],
                    t["layer"],
                    CREATOR,
                    "王恩俊",
                    t["comment"],
                    t["table_type"],
                    t["storage_location"],
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    t["is_partitioned"],
                    0,
                    0,
                    0,
                    None,
                    None,
                    None,
                    t["compress_format"] or None,
                    t["storage_format"] or None,
                    None,
                    dt_str,
                )
            )
        cur.executemany(
            "INSERT INTO ods_meta_table_info_dd ("
            "id, catalog_name, database_name, table_name, layer, table_creator_id, "
            "table_creator_name, comment, table_type, storage_location, file_count, storage_size_mb, "
            "daily_file_inc, daily_size_inc_mb, last_access_time, create_time, is_partitioned, "
            "visit_count, is_deleted, is_cold, partition_count, small_file_count, lifecycle_days, "
            "compress_format, storage_format, task_id, dt"
            ") VALUES (" + ",".join(["%s"] * 27) + ")",
            table_rows,
        )

        column_rows = []
        for i, c in enumerate(columns_meta, start=1):
            column_rows.append(
                (
                    i,
                    CATALOG,
                    c["database_name"],
                    c["table_name"],
                    c["column_name"],
                    c["data_type"],
                    c["column_desc"],
                    c["ordinal_position"],
                    c["is_partition_key"],
                    CREATOR,
                    now,
                    CREATOR,
                    now,
                    dt_str,
                )
            )
        cur.executemany(
            "INSERT INTO ods_meta_columns_info_dd ("
            "id, catalog_name, database_name, table_name, column_name, data_type, column_desc, "
            "ordinal_position, is_partition_key, create_by, create_time, update_by, update_time, dt"
            ") VALUES (" + ",".join(["%s"] * 14) + ")",
            column_rows,
        )

        lineage_rows = []
        for i, (sdb, stab, tdb, ttab) in enumerate(
            sorted(edges, key=lambda e: (e[2], e[3], e[0], e[1])), start=1
        ):
            lineage_rows.append(
                (
                    i,
                    CATALOG,
                    sdb,
                    stab,
                    layer_of(sdb),
                    CATALOG,
                    tdb,
                    ttab,
                    layer_of(tdb),
                    1,
                    "sql_parser",
                    now,
                    "sql_parser",
                    now,
                    now,
                    dt_str,
                )
            )
        cur.executemany(
            "INSERT INTO ods_meta_table_lineage_dd ("
            "id, source_catalog_name, source_database_name, source_table_name, source_table_layer, "
            "target_catalog_name, target_database_name, target_table_name, target_table_layer, "
            "lineage_type, create_by, create_time, update_by, update_time, sync_timestamp, dt"
            ") VALUES (" + ",".join(["%s"] * 16) + ")",
            lineage_rows,
        )
        conn.commit()
        cur.close()
        print(
            f"已写入 MySQL data_metadata（dt={dt_str}）：表 {len(table_rows)} 行、"
            f"字段 {len(column_rows)} 行、血缘 {len(lineage_rows)} 行"
        )
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="解析生鲜数仓 SQL -> MySQL 元数据表")
    parser.add_argument("--sql-dir", default=SQL_DIR, help="SQL 目录（默认 data/fresh_warehouse_sql）")
    parser.add_argument("--dt", default=dt.datetime.now().strftime("%Y%m%d"), help="快照业务日期 YYYYMMDD")
    parser.add_argument("--dry-run", action="store_true", help="只解析并打印统计，不写库")
    args = parser.parse_args()

    tables_meta, columns_meta = [], []
    for fname in DDL_FILES:
        t_part, c_part = parse_ddl(os.path.join(args.sql_dir, fname))
        tables_meta.extend(t_part)
        columns_meta.extend(c_part)
    dml_paths = [os.path.join(args.sql_dir, f) for f in DML_FILES]
    missing = [p for p in dml_paths if not os.path.exists(p)]
    if missing:
        raise FileNotFoundError(f"缺少 ETL SQL: {missing}")
    edges, stats = parse_lineage(dml_paths)

    table_names = {(t["database_name"], t["table_name"]) for t in tables_meta}
    unknown = sorted({(e[0], e[1]) for e in edges if (e[0], e[1]) not in table_names} | {
        (e[2], e[3]) for e in edges if (e[2], e[3]) not in table_names
    })
    by_layer = {}
    for t in tables_meta:
        by_layer[t["layer"]] = by_layer.get(t["layer"], 0) + 1

    print(f"DDL: {len(tables_meta)} 张表 ({by_layer})，{len(columns_meta)} 个字段")
    print(
        f"ETL: {stats['parsed']}/{stats['statements']} 条 INSERT 解析成功，"
        f"{len(edges)} 条唯一边（覆盖 {len({(e[2], e[3]) for e in edges})} 张下游表）"
    )
    if stats["failed"]:
        print("解析失败：")
        for f, err in stats["failed"]:
            print("  -", f, err)
    if unknown:
        print("警告：血缘中出现 DDL 未定义的表:", unknown)

    if args.dry_run:
        return 0 if not stats["failed"] else 1
    if stats["failed"]:
        print("存在解析失败，已中止写库（避免写入不完整血缘）。")
        return 1
    write_to_mysql(tables_meta, columns_meta, edges, args.dt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
