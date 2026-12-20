#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Doris 向量检索轻量封装

项目文档的 rag.py 里有这样一段调用（但文档没有给出该模块源码）：

    auth = AuthOptions(host=..., query_port=9030, user="root", password="")
    client = DorisVectorClient(database="doris_document_db", auth_options=auth)
    table = client.open_table("doris_vector_table")
    results = table.search(query_vec, metric_type="l2_distance").limit(3).select(["content"]).to_list()

这里按同样的调用方式实现一个最小版本：用 mysql-connector 连 Doris FE 的 9030 端口，
走 MySQL 协议执行 `l2_distance_approximate(embedding, [...])` 近似检索。
"""
import mysql.connector

# metric_type -> Doris 近似距离函数
METRIC_FUNC = {
    "l2_distance": "l2_distance_approximate",
    "inner_product": "inner_product_approximate",
}


class AuthOptions:
    """连接参数（与文档调用方式一致）"""

    def __init__(self, host="localhost", query_port=9030, http_port=8030, user="root", password=""):
        self.host = host
        self.query_port = query_port
        self.http_port = http_port
        self.user = user
        self.password = password


def _vec_literal(vec):
    """把向量转成 Doris SQL 数组字面量：[0.10000000, 0.20000000, ...]"""
    return "[" + ", ".join(f"{float(x):.8f}" for x in vec) + "]"


class DorisVectorClient:
    """Doris 向量库客户端（连接由调用方负责 close）"""

    def __init__(self, database="default", auth_options=None):
        self.database = database
        self.auth_options = auth_options or AuthOptions()
        self.connection = mysql.connector.connect(
            host=self.auth_options.host,
            port=self.auth_options.query_port,
            user=self.auth_options.user,
            password=self.auth_options.password,
            database=self.database,
        )
        self.cursor = self.connection.cursor()

    def open_table(self, table_name):
        return DorisTable(self, table_name)

    def execute(self, sql):
        self.cursor.execute(sql)
        return self.cursor.fetchall()

    def close(self):
        try:
            self.cursor.close()
        finally:
            self.connection.close()


class DorisTable:
    """表句柄：table.search(vec, metric_type=...) 返回查询构造器"""

    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name

    def search(self, query_vector, metric_type="l2_distance", vector_column="embedding"):
        return VectorSearchQuery(self, query_vector, metric_type, vector_column)


class VectorSearchQuery:
    """链式查询构造器：.limit(n).select([...]).to_list()"""

    def __init__(self, table, query_vector, metric_type="l2_distance", vector_column="embedding"):
        self.table = table
        self.query_vector = query_vector
        self.metric_type = metric_type
        self.vector_column = vector_column
        self.limit_value = 10
        self.selected_columns = None

    def limit(self, n):
        self.limit_value = int(n)
        return self

    def select(self, columns):
        self.selected_columns = list(columns)
        return self

    def to_list(self):
        func = METRIC_FUNC.get(self.metric_type)
        if func is None:
            raise ValueError(f"不支持的 metric_type: {self.metric_type}")
        cols = self.selected_columns or [self.vector_column]
        col_sql = ", ".join(f"`{c}`" for c in cols)
        sql = (
            f"SELECT {col_sql}, {func}(`{self.vector_column}`, {_vec_literal(self.query_vector)}) AS distance "
            f"FROM `{self.table.table_name}` "
            f"ORDER BY distance "
            f"LIMIT {self.limit_value}"
        )
        rows = self.table.client.execute(sql)
        result = []
        for row in rows:
            item = {c: row[i] for i, c in enumerate(cols)}
            result.append(item)
        return result
