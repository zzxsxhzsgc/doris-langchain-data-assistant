#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据源连接工具（对应项目文档 datasource.py）

支持 MySQL 元数据库（表信息 / 字段信息 / 表血缘）的连接、查询，
以及按关键词模糊匹配的 3 个查询函数（模拟 Hive -> MySQL 元数据同步链路的结果）。
"""
import logging
from typing import Dict, List, Optional

import mysql.connector
from mysql.connector import Error

from config import DB_CONFIG_META

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class DatabaseConnector:
    """MySQL 连接器类"""

    def __init__(self, host=None, user=None, password=None, database=None, port=None):
        self.host = host or DB_CONFIG_META["host"]
        self.user = user or DB_CONFIG_META["user"]
        self.password = password or DB_CONFIG_META["password"]
        self.database = database or DB_CONFIG_META["database"]
        self.port = port or DB_CONFIG_META["port"]
        self.connection = None
        self.cursor = None

    def connect(self) -> bool:
        """连接到数据库"""
        try:
            self.connection = mysql.connector.connect(
                host=self.host,
                user=self.user,
                password=self.password,
                database=self.database,
                port=self.port,
                charset="utf8mb4",
                auth_plugin="mysql_native_password",
            )
            if self.connection.is_connected():
                self.cursor = self.connection.cursor(dictionary=True)
                logger.info("成功连接到MySQL服务器")
                return True
        except Error as e:
            logger.error(f"数据库连接失败: {e}")
            return False
        return False

    def execute_query(self, query: str, params: tuple = None) -> Optional[List[Dict]]:
        """执行查询语句，返回字典列表或 None"""
        try:
            if not self.connection or not self.connection.is_connected():
                if not self.connect():
                    return None
            self.cursor.execute(query, params or ())
            results = self.cursor.fetchall()
            logger.info(f"查询执行成功，返回 {len(results)} 条记录")
            return results
        except Error as e:
            logger.error(f"查询执行失败: {e}")
            return None

    def close(self):
        """关闭数据库连接"""
        if self.cursor:
            self.cursor.close()
        if self.connection and self.connection.is_connected():
            self.connection.close()


def _new_connector():
    return DatabaseConnector(
        host=DB_CONFIG_META["host"],
        user=DB_CONFIG_META["user"],
        password=DB_CONFIG_META["password"],
        database=DB_CONFIG_META["database"],
        port=DB_CONFIG_META["port"],
    )


def search_by_table(keyword: str):
    """根据表名/表描述关键字模糊查询表信息（ods_meta_table_info_dd）"""
    db = _new_connector()
    try:
        if db.connect():
            query = """
                SELECT table_name, catalog_name, database_name, layer,
                       table_creator_name, comment, table_type, storage_location,
                       storage_size_mb, visit_count, create_time, is_deleted
                FROM ods_meta_table_info_dd
                WHERE (table_name LIKE %s
                       OR comment LIKE %s)
                  AND dt = (SELECT MAX(dt) FROM ods_meta_table_info_dd)
                ORDER BY table_name
            """
            params = (f"%{keyword}%", f"%{keyword}%")
            return db.execute_query(query, params)
    finally:
        db.close()


def search_by_table_lineage(keyword: str):
    """根据表名关键字模糊查询表血缘关系（ods_meta_table_lineage_dd）"""
    db = _new_connector()
    try:
        if db.connect():
            query = """
                SELECT * FROM ods_meta_table_lineage_dd
                WHERE (source_table_name LIKE %s
                       OR target_table_name LIKE %s)
                  AND dt = (SELECT MAX(dt) FROM ods_meta_table_lineage_dd)
                ORDER BY source_table_name, target_table_name
            """
            params = (f"%{keyword}%", f"%{keyword}%")
            return db.execute_query(query, params)
    finally:
        db.close()


def search_by_column(keyword: str):
    """根据字段名/字段描述关键字模糊查询字段信息（ods_meta_columns_info_dd）"""
    db = _new_connector()
    try:
        if db.connect():
            query = """
                SELECT * FROM ods_meta_columns_info_dd
                WHERE (column_name LIKE %s
                       OR column_desc LIKE %s)
                  AND dt = (SELECT MAX(dt) FROM ods_meta_columns_info_dd)
                ORDER BY column_name
            """
            params = (f"%{keyword}%", f"%{keyword}%")
            return db.execute_query(query, params)
    finally:
        db.close()


if __name__ == "__main__":
    print("======")
    print(search_by_table("dws_user_behavior_1d"))
    print("======")
    # print(search_by_column("user"))
