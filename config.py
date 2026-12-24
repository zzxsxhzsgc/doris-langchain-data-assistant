# -*- coding: utf-8 -*-
"""项目配置：数据库连接信息

目前只有 Doris 的配置；后续阶段会在这里补充 MySQL 配置
（DB_CONFIG_BUSINESS / DB_CONFIG_META），与项目文档里的 config.py 保持一致。
"""
from pathlib import Path

from dotenv import load_dotenv

# 自动加载项目根目录下的 .env 文件（里面放 DASHSCOPE_API_KEY=sk-xxx）。
# 任何模块只要 import 了 config，os.getenv("DASHSCOPE_API_KEY") 就能读到。
load_dotenv(Path(__file__).resolve().parent / ".env")

BASE_DIR = Path(__file__).resolve().parent

# ---------- 离线流程（文档向量化）相关配置 ----------
# 知识库目录：离线流程读取这里的 .md / 上传的文档做向量化
KNOWLEDGE_DIR = str(BASE_DIR / "data" / "knowledge")
# 文档切分参数（与项目文档一致）
CHUNK_SIZE = 500
CHUNK_OVERLAP = 50
# embedding 模型与维度（维度和 Doris 向量表 dim=512 一致）
EMBEDDING_MODEL = "text-embedding-v3"
EMBEDDING_DIM = 512
# 向量去重阈值：新向量与库中已有向量的余弦相似度 > 该值则判定为重复，不写入
DEDUP_THRESHOLD = 0.9

# Doris（FE 走 MySQL 协议，端口 9030；root 默认空密码）
DORIS_CONFIG = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "",
    "database": "doris_document_db",
    "port": 9030,
}

# MySQL 业务库：用户 / 对话历史 / 文件上传记录
# 注意：端口是 3307（本机 3306 被系统自带的 MySQL80 服务占用，我们用容器里的 MySQL）
DB_CONFIG_BUSINESS = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "123456",
    "database": "business_db",
    "port": 3307,
}

# MySQL 元数据库：表信息 / 字段信息 / 表血缘（模拟 Hive -> MySQL 同步链路的结果）
DB_CONFIG_META = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "123456",
    "database": "data_metadata",
    "port": 3307,
}

# MySQL 示例数仓（dwd / dws 两个库）：供「数据查询」意图演示 Text-to-SQL 执行，见 sql/03_mysql_warehouse_data.sql
# 不指定 database：SQL 里用 库名.表名 完整写法（如 dwd.dwd_user_login_di）
DB_CONFIG_WAREHOUSE = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "123456",
    "port": 3307,
}
