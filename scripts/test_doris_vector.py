#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最小闭环验证：写入 3 条 512 维测试向量，用 l2_distance_approximate 做 ANN 近似检索。

用法（在项目根目录的终端里）：
    python scripts/test_doris_vector.py
"""
import math
import os
import sys
import time

import mysql.connector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # 保证能 import 到项目根目录的 config.py

from config import DORIS_CONFIG  # noqa: E402

TEST_DOC = "step1_test"
DIM = 512


def vec_literal(vec):
    """SQL 查询里的数组字面量，如 [1.000000, 0.000000, ...]"""
    return "[" + ", ".join(f"{x:.6f}" for x in vec) + "]"


def vec_value(vec):
    """写入 embedding 列用的字符串，如 '[1.0, 0.0, ...]'"""
    return "[" + ", ".join(repr(float(x)) for x in vec) + "]"


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    # 三条确定性测试向量：
    #   A = [1, 0, 0, ...]
    #   C = 归一化后的 [0.99, 0.1, 0, ...]，与 A 很接近 -> 期望距离约 0.10
    #   B = [0, 1, 0, ...]，与 A 正交        -> 期望距离约 1.414
    a = [0.0] * DIM
    a[0] = 1.0
    b = [0.0] * DIM
    b[1] = 1.0
    c = [0.0] * DIM
    c[0] = 0.99
    c[1] = 0.1
    norm = math.sqrt(sum(x * x for x in c))
    c = [x / norm for x in c]
    rows = [("A", a), ("C", c), ("B", b)]

    conn = mysql.connector.connect(**DORIS_CONFIG)
    cur = conn.cursor(dictionary=True)

    # 清掉上次可能残留的测试数据
    cur.execute("DELETE FROM doris_vector_table WHERE document_name = %s", (TEST_DOC,))
    conn.commit()

    # 写入 3 条测试向量
    for name, vec in rows:
        cur.execute(
            "INSERT INTO doris_vector_table (document_name, content, embedding) "
            "VALUES (%s, %s, %s)",
            (TEST_DOC, name, vec_value(vec)),
        )
    conn.commit()
    print(f"已写入 3 条测试向量（document_name={TEST_DOC}，content 依次为 A/C/B）")
    time.sleep(2)  # 等数据可见、索引生效

    # 以 A 作查询向量，做 ANN 近似检索（写法与项目文档一致）
    sql = (
        "SELECT document_name, content, "
        f"l2_distance_approximate(embedding, {vec_literal(a)}) AS distance "
        "FROM doris_vector_table "
        "ORDER BY distance "
        "LIMIT 3"
    )
    cur.execute(sql)
    result = cur.fetchall()
    print("查询结果（按 distance 从近到远）:")
    for r in result:
        print(f"    content={r['content']}  distance={float(r['distance']):.6f}")

    ok_shape = len(result) == 3
    check("返回 3 条结果", ok_shape, len(result))
    if ok_shape:
        order = [r["content"] for r in result]
        dists = [float(r["distance"]) for r in result]
        check("最近邻顺序为 A -> C -> B", order == ["A", "C", "B"], order)
        check("A 与自身距离约 0", dists[0] < 1e-4, f"{dists[0]:.6f}")
        check("A 与 C 距离约 0.10", 0.05 < dists[1] < 0.20, f"{dists[1]:.6f}")
        check("A 与 B 距离约 1.414", 1.30 < dists[2] < 1.50, f"{dists[2]:.6f}")

    # 清理测试数据，保持表干净
    cur.execute("DELETE FROM doris_vector_table WHERE document_name = %s", (TEST_DOC,))
    conn.commit()
    cur.close()
    conn.close()

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：Doris 向量写入 + ANN 近似检索正常，测试数据已清理。")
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
