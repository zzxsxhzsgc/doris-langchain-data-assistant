#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证离线流程：知识库文档 -> 切分 -> embedding -> 余弦去重 -> 写入 Doris -> 向量检索召回 -> 按文档删除。

用法（在项目根目录的终端里）：
    python scripts/test_offline_flow.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # 保证能 import 到项目根目录的模块

from config import KNOWLEDGE_DIR  # noqa: E402
from vector_build import MysqlConnector, embed_text  # noqa: E402

DOC_NAME = "index_define.md"
TMP_DOC = "offline_test_tmp"


def vec_literal(vec):
    """SQL 查询里的数组字面量，如 [0.100000, 0.200000, ...]"""
    return "[" + ", ".join(f"{x:.6f}" for x in vec) + "]"


def search(conn, question, limit=3):
    """把问题向量化 -> Doris ANN 近似检索 -> 返回 [(content, distance), ...]"""
    qvec = embed_text(question)
    sql = (
        "SELECT document_name, content, "
        f"l2_distance_approximate(embedding, {vec_literal(qvec)}) AS distance "
        "FROM doris_vector_table "
        "ORDER BY distance "
        f"LIMIT {limit}"
    )
    conn.cursor.execute(sql)
    rows = conn.cursor.fetchall()
    return [(r[1], float(r[2])) for r in rows]


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    # 0) 知识库目录里有 .md 文档
    mds = [f for f in os.listdir(KNOWLEDGE_DIR) if f.endswith(".md")]
    check("知识库目录里有 .md 文档", bool(mds), mds)

    conn = MysqlConnector()

    # 1) 第一次写入（全新的库会全部插入；之前跑过的话会全部判重，都属正常）
    stats1 = conn.data_opt_add(DOC_NAME)
    print(f"第 1 次写入: {stats1}")

    # 2) 相同文档再跑一次：所有 chunk 都应被判为重复 -> 插入 0 条（验证余弦去重）
    stats2 = conn.data_opt_add(DOC_NAME)
    print(f"第 2 次写入: {stats2}")
    check("重复写入被余弦相似度去重（插入 0 条）", stats2["inserted"] == 0, stats2)
    check("第 2 次所有 chunk 都判为重复", stats2["duplicates"] == stats2["chunks"], stats2)

    # 3) 库里该文档的向量条数应等于 chunk 数
    conn.cursor.execute(
        "SELECT COUNT(*) FROM doris_vector_table WHERE document_name = %s", (DOC_NAME,)
    )
    total = conn.cursor.fetchone()[0]
    check("Doris 中该文档向量条数 == chunk 数", total == stats1["chunks"], f"库中 {total} / chunk {stats1['chunks']}")

    # 4) 语义检索验证：问「支付GMV的指标口径是什么」
    r1 = search(conn, "支付GMV的指标口径是什么")
    print("检索1「支付GMV的指标口径是什么」top3:")
    for content, dist in r1:
        print(f"    distance={dist:.4f}  {content[:46].replace(chr(10), ' ')}...")
    check("检索1 top1 命中『支付GMV与净GMV』段落", "支付GMV" in r1[0][0], r1[0][0][:30].replace("\n", " "))

    # 5) 语义检索验证：问「履约P90和准时率怎么算」
    r2 = search(conn, "履约P90和准时率怎么算")
    print("检索2「履约P90和准时率怎么算」top3:")
    for content, dist in r2:
        print(f"    distance={dist:.4f}  {content[:46].replace(chr(10), ' ')}...")
    check(
        "检索2 top3 含『履约/准时率』相关内容",
        any("P90" in c or "准时率" in c for c, _ in r2),
        [c[:14].replace("\n", " ") for c, _ in r2],
    )

    # 6) 按 document_name 删除验证（用一个临时 document_name 插一条，再删掉）
    conn.cursor.execute("DELETE FROM doris_vector_table WHERE document_name = %s", (TMP_DOC,))
    conn.conn.commit()
    conn.cursor.execute(
        "INSERT INTO doris_vector_table (document_name, content, embedding) VALUES (%s, %s, %s)",
        (TMP_DOC, "tmp", "[" + ", ".join(["0.0"] * 511 + ["1.0"]) + "]"),
    )
    conn.conn.commit()
    deleted = conn.data_opt_delete(TMP_DOC)
    check("data_opt_delete 能按 document_name 清除向量", deleted == 1, f"删除 {deleted} 条")
    conn.cursor.execute(
        "SELECT COUNT(*) FROM doris_vector_table WHERE document_name = %s", (TMP_DOC,)
    )
    left = conn.cursor.fetchone()[0]
    check("删除后该文档记录数为 0", left == 0, left)

    conn.close()

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：离线流程正常，知识库已写入 Doris（保留为后续 RAG 使用）。")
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
