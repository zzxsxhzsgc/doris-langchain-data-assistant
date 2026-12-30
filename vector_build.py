#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线流程：业务文档 -> 解析文本 -> 切分 -> embedding -> 余弦相似度去重 -> 写入 Doris 向量表

对应项目文档「离线流程」：
  文件上传 -> 保存文件 -> 切割文件 -> 构建向量
  -> 判断 Doris 中是否已存在该向量（余弦相似度）-> 不存在则插入 Doris 中
  文件删除 -> 直接通过 document_name 清除 Doris 中该文档的所有数据

支持 .md / .txt / .json / .csv / .xlsx / .docx / .pdf / .doc（解析细节见 document_parser.py）
"""
import ast
import os

import mysql.connector
import numpy as np
from dashscope import TextEmbedding
from langchain_text_splitters import RecursiveCharacterTextSplitter

import config  # noqa: F401  触发 .env 加载
from config import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DEDUP_THRESHOLD,
    DORIS_CONFIG,
    EMBEDDING_DIM,
    EMBEDDING_MODEL,
    KNOWLEDGE_DIR,
)
from document_parser import SUPPORTED_EXTENSIONS, DocumentParseError, extract_text

API_KEY = os.getenv("DASHSCOPE_API_KEY")


def _to_vec(value):
    """把向量统一成 np.ndarray（Doris 取出的 array<float> 可能是 '[0.1, 0.2, ...]' 字符串）"""
    if isinstance(value, np.ndarray):
        return value.astype(float)
    if isinstance(value, (list, tuple)):
        return np.asarray(value, dtype=float)
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    return np.asarray(ast.literal_eval(str(value)), dtype=float)


def _normalize(vec):
    """返回单位向量，方便用点积算余弦相似度"""
    v = _to_vec(vec)
    norm = np.linalg.norm(v)
    return v / norm if norm != 0 else v


def cosine_similarity(vec1, vec2):
    """计算两个向量的余弦相似度（输入可以是 list 或 '[0.1, 0.2, ...]' 这样的字符串）"""
    n1, n2 = np.linalg.norm(_to_vec(vec1)), np.linalg.norm(_to_vec(vec2))
    if n1 == 0 or n2 == 0:
        return 0.0
    return float(np.dot(_normalize(vec1), _normalize(vec2)))


def embed_text(text):
    """调用百炼 text-embedding-v3 生成 512 维向量，返回 list[float]"""
    resp = TextEmbedding.call(
        model=EMBEDDING_MODEL,
        input=text,
        dimension=EMBEDDING_DIM,
        api_key=API_KEY,
    )
    if getattr(resp, "status_code", None) != 200:
        raise RuntimeError(
            f"embedding 调用失败: {getattr(resp, 'code', '')} {getattr(resp, 'message', '')}"
        )
    return resp.output["embeddings"][0]["embedding"]


def split_document(text, ext=".md"):
    """按格式选择分隔符切分文本；.md 保持原有分隔符以兼容既有知识库切片"""
    if ext.lower() == ".md":
        separators = ["# ", "\n\n", "\n", "。"]
    else:
        separators = ["\n\n", "\n", "。", "；", "！", "？", "，", " ", ""]
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=separators,
        length_function=len,
    )
    return [chunk for chunk in text_splitter.split_text(text) if chunk.strip()]


def build_vector(document_name):
    """读取知识库目录下指定的单个文档 -> 解析文本 -> 切分 -> embedding

    document_name 是 knowledge 目录下的文件名（内置知识库为 index_define.md，
    上传文档为 <uuid>_<文件名>.<扩展名>）。支持 .md / .txt / .json / .csv /
    .xlsx / .docx / .pdf / .doc（部分格式见 document_parser.py）。
    只处理这一个文件，避免上传/重建一个文档时把其它文档重复向量化，
    也避免把其它文档的 chunk 错标成当前文档。
    返回 [(document_name, chunk, embedding_str), ...]
    """
    if not document_name or os.path.basename(document_name) != document_name:
        raise ValueError(f"非法的 document_name: {document_name!r}")
    ext = os.path.splitext(document_name)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件格式: {document_name}（支持 {', '.join(sorted(SUPPORTED_EXTENSIONS))}）")
    file_path = os.path.join(KNOWLEDGE_DIR, document_name)
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"知识库文件不存在: {file_path}")

    doc = extract_text(file_path)
    chunks = split_document(doc, ext)
    if not chunks:
        raise DocumentParseError("文件内容为空或无法切分为文本片段")

    embeddings_data = []
    for chunk in chunks:
        vec = embed_text(chunk)
        embeddings_data.append((document_name, chunk, str(vec)))
    return embeddings_data


class MysqlConnector:
    """向量库连接器（Doris FE 兼容 MySQL 协议，用 mysql-connector 连 9030 端口）"""

    def __init__(self):
        self.conn = mysql.connector.connect(charset="utf8mb4", **DORIS_CONFIG)
        self.cursor = self.conn.cursor()

    def data_opt_add(self, document_name):
        """构建文档向量 -> 余弦相似度去重 -> 写入 Doris

        返回统计信息 {"chunks": 切片数, "inserted": 新插入数, "duplicates": 判重数}
        """
        embeddings_data = build_vector(document_name)
        print(f"文档切分 + embedding 完成：共 {len(embeddings_data)} 个 chunk")

        # 查询数据库中现有的向量数据
        self.cursor.execute("SELECT document_name, content, embedding FROM doris_vector_table")
        existing_data = self.cursor.fetchall()
        print(f"数据库中已有 {len(existing_data)} 条向量记录")

        # 基于余弦相似度的重复检测（与库中已有向量比 + 与本批已接受的新向量比）
        pool_norm = [_normalize(row[2]) for row in existing_data]
        unique_embeddings_data = []
        duplicate_count = 0
        for doc_name, chunk, new_embedding in embeddings_data:
            new_norm = _normalize(new_embedding)
            is_duplicate = False
            for existing_norm in pool_norm:
                similarity = float(np.dot(new_norm, existing_norm))
                if similarity > DEDUP_THRESHOLD:
                    is_duplicate = True
                    break
            if is_duplicate:
                duplicate_count += 1
            else:
                unique_embeddings_data.append((doc_name, chunk, new_embedding))
                pool_norm.append(new_norm)

        # 仅插入不重复的数据
        if unique_embeddings_data:
            insert_sql = (
                "INSERT INTO doris_vector_table (document_name, content, embedding) "
                "VALUES (%s, %s, %s)"
            )
            self.cursor.executemany(insert_sql, unique_embeddings_data)
            self.conn.commit()
        print(f"去重结果：跳过 {duplicate_count} 条重复，插入 {len(unique_embeddings_data)} 条新向量")
        return {
            "chunks": len(embeddings_data),
            "inserted": len(unique_embeddings_data),
            "duplicates": duplicate_count,
        }

    def data_opt_delete(self, document_name):
        """根据 document_name 从向量库中删除该文档的所有记录，返回删除条数"""
        try:
            self.cursor.execute(
                "SELECT COUNT(*) FROM doris_vector_table WHERE document_name = %s",
                (document_name,),
            )
            deleted_count = self.cursor.fetchone()[0]
            if deleted_count > 0:
                self.cursor.execute(
                    "DELETE FROM doris_vector_table WHERE document_name = %s",
                    (document_name,),
                )
                self.conn.commit()
                print(f"已删除文档 '{document_name}' 相关的 {deleted_count} 条记录")
            else:
                print(f"文档 '{document_name}' 在向量库中没有记录，无需删除")
            return deleted_count
        except mysql.connector.Error as e:
            self.conn.rollback()
            print(f"删除文档 '{document_name}' 时出错: {e}")
            return 0

    def data_opt_select(self):
        """查询向量库全部数据，返回 [(document_name, content, embedding), ...]"""
        self.cursor.execute("SELECT document_name, content, embedding FROM doris_vector_table")
        return self.cursor.fetchall()

    def close(self):
        self.cursor.close()
        self.conn.close()
