#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""指标口径 RAG 系统（对应项目文档 rag.py）

根据意图类型检索上下文，再和对话历史一起组装 prompt 交给大模型：
- table    -> MySQL 元数据模糊匹配（ods_meta_table_info_dd 表信息 + ods_meta_table_lineage_dd 表血缘），带 表信息/表血缘 的 DDL 说明；
              元数据未命中时回退 Doris 向量检索（管理员上传的建表语句文档）
- column   -> MySQL 元数据模糊匹配（ods_meta_columns_info_dd），带 字段信息 的 DDL 说明；
              元数据未命中时回退 Doris 向量检索（管理员上传的建表语句文档）
- document -> embedding + Doris ANN 向量检索（指标口径文档）+ 对话历史 -> LLM 输出 Markdown
- data     -> Text-to-SQL 数据查询（融合 SQLBot 智能问数）：生成 SQL -> 只读校验 -> MySQL 示例数仓执行 -> LLM 组织回答
- 其他     -> 固定话术引导用户明确提问
"""
import json
import os
import sys

import dashscope
from dashscope import TextEmbedding
from langchain_community.chat_models.tongyi import ChatTongyi
from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages import message_to_dict, messages_from_dict
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables.history import RunnableWithMessageHistory

import config
from config import BASE_DIR, DORIS_CONFIG, EMBEDDING_DIM, EMBEDDING_MODEL
from datasource import search_by_column, search_by_table, search_by_table_lineage
from doris_vector_search import AuthOptions, DorisVectorClient
from text_to_sql import history_to_text, query_business_data
from utils import serialize_for_json
from vector_build import MysqlConnector

dashscope.api_key = os.getenv("DASHSCOPE_API_KEY")
CHAT_HISTORY_DIR = str(BASE_DIR / "data" / "chat_history")

# Windows 控制台默认 GBK，检索内容/模型输出里的特殊符号无法编码时只替换、不抛异常
try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

TABLE_DDL = """CREATE TABLE `ods_meta_table_info_dd` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `catalog_name` varchar(255) DEFAULT NULL COMMENT '数据源或集群名称',
  `database_name` varchar(255) DEFAULT NULL COMMENT '库名',
  `table_name` varchar(255) DEFAULT NULL COMMENT '表名',
  `layer` varchar(20) DEFAULT NULL COMMENT '分层（ODS/DWD/DWS/ADS）',
  `table_creator_id` varchar(100) DEFAULT NULL COMMENT '表创建人ID',
  `table_creator_name` varchar(100) DEFAULT NULL COMMENT '表创建人姓名',
  `comment` text COMMENT '表描述',
  `table_type` tinyint DEFAULT NULL COMMENT '1-内部表, 2-外部表, 3-视图',
  `storage_location` varchar(500) DEFAULT NULL COMMENT '表存储路径',
  `file_count` bigint DEFAULT NULL,
  `storage_size_mb` decimal(18,2) DEFAULT NULL COMMENT '逻辑存储量（MB，不含副本）',
  `daily_file_inc` bigint DEFAULT NULL COMMENT '日新增文件数',
  `daily_size_inc_mb` decimal(18,2) DEFAULT NULL COMMENT '日新增存储量（MB）',
  `last_access_time` datetime DEFAULT NULL COMMENT '最后访问时间',
  `create_time` datetime DEFAULT NULL COMMENT '表创建时间',
  `is_partitioned` tinyint DEFAULT NULL COMMENT '是否分区表：1-是，0-否',
  `visit_count` bigint DEFAULT NULL COMMENT '总访问次数',
  `is_deleted` tinyint DEFAULT NULL COMMENT '是否已下线：1-是，0-否',
  `is_cold` tinyint DEFAULT NULL COMMENT '是否30天无访问：1-是，0-否',
  `partition_count` bigint DEFAULT NULL COMMENT '分区数量',
  `small_file_count` bigint DEFAULT NULL COMMENT '小文件数量（<128MB）',
  `lifecycle_days` bigint DEFAULT NULL COMMENT '表生命周期（天）',
  `compress_format` varchar(50) DEFAULT NULL COMMENT '压缩格式',
  `storage_format` varchar(50) DEFAULT NULL COMMENT '存储格式（如 PARQUET/ORC）',
  `task_id` varchar(255) DEFAULT NULL COMMENT '关联的任务ID',
  `dt` varchar(8) NOT NULL COMMENT '业务日期，格式：YYYYMMDD',
  PRIMARY KEY (`id`,`dt`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='ODS层-元数据域-表信息-全量表'
CREATE TABLE `ods_meta_table_lineage_dd` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `source_catalog_name` varchar(255) DEFAULT NULL COMMENT '上游数据源或集群名称',
  `source_database_name` varchar(255) DEFAULT NULL COMMENT '上游数据库名',
  `source_table_name` varchar(255) DEFAULT NULL COMMENT '上游表名',
  `source_table_layer` varchar(20) DEFAULT NULL COMMENT '上游表分层',
  `target_catalog_name` varchar(255) DEFAULT NULL COMMENT '下游数据源或集群名称',
  `target_database_name` varchar(255) DEFAULT NULL COMMENT '下游数据库名',
  `target_table_name` varchar(255) DEFAULT NULL COMMENT '下游表名',
  `target_table_layer` varchar(20) DEFAULT NULL COMMENT '下游表分层',
  `lineage_type` tinyint DEFAULT NULL COMMENT '血缘关系类型：-1=上游，1=下游',
  `create_by` varchar(100) DEFAULT NULL COMMENT '创建人',
  `create_time` datetime DEFAULT NULL COMMENT '创建时间',
  `update_by` varchar(100) DEFAULT NULL COMMENT '最后更新人',
  `update_time` datetime DEFAULT NULL COMMENT '最后更新时间',
  `sync_timestamp` datetime DEFAULT NULL COMMENT '血缘同步时间',
  `dt` varchar(8) NOT NULL COMMENT '业务日期，格式：YYYYMMDD',
  PRIMARY KEY (`id`,`dt`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='ODS层-元数据域-表血缘信息-全量表'"""

COLUMN_DDL = """CREATE TABLE `ods_meta_columns_info_dd` (
  `id` bigint NOT NULL COMMENT '主键ID',
  `catalog_name` varchar(255) DEFAULT NULL COMMENT '数据源或集群名称',
  `database_name` varchar(255) DEFAULT NULL COMMENT '数据库名',
  `table_name` varchar(255) DEFAULT NULL COMMENT '表名',
  `column_name` varchar(255) DEFAULT NULL COMMENT '字段名称',
  `data_type` varchar(100) DEFAULT NULL COMMENT '字段数据类型',
  `column_desc` text COMMENT '字段描述或业务含义',
  `ordinal_position` int DEFAULT NULL COMMENT '字段在表中的位置（从1开始）',
  `is_partition_key` tinyint DEFAULT NULL COMMENT '是否为分区字段：0-否，1-是',
  `create_by` varchar(100) DEFAULT NULL COMMENT '创建人',
  `create_time` datetime DEFAULT NULL COMMENT '创建时间',
  `update_by` varchar(100) DEFAULT NULL COMMENT '最后更新人',
  `update_time` datetime DEFAULT NULL COMMENT '最后更新时间',
  `dt` varchar(8) NOT NULL COMMENT '业务日期，格式：YYYYMMDD',
  PRIMARY KEY (`id`,`dt`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='ODS层-元数据域-字段信息-全量表'"""

TABLE_PROMPT = (
    """你是一个专业的数据分析师助手，负责回答【表信息查询】相关问题。
你的回答将直接以 **Markdown** 形式展示在前端页面，请严格遵守 Markdown 语法与换行规则。

基于以下相关信息来回答问题：
【表的数据】
{metric_context}

【表的ddl】
"""
    + TABLE_DDL
    + """

【对话历史】
{chat_history}

【用户问题】
{input}

请给出专业、准确的回答。如果信息不足，请说明需要补充的内容。

回答要求（必须遵守）：

#### 1️⃣ 表是否存在
- 使用四级标题 `#### 表确认`
- 明确说明表是否存在
- 若不存在，请直接说明原因（如：未查询到对应表）

#### 2️⃣ 表的业务含义
- 使用四级标题 `#### 表说明`
- 说明该表的业务背景、用途和所在分层（ODS/DWD/DWS/ADS）

#### 3️⃣ 核心字段说明
- 使用四级标题 `#### 核心字段`
- 仅挑选 **最关键字段**（不超过 5 个）
- 每个字段一行，说明其业务含义

#### 4️⃣ 上下游血缘
- 上游表：列出【表的数据】中查询到的上游表（含库名与分层），没有则写"未查询到上游表"
- 下游表：列出【表的数据】中查询到的下游表（含库名与分层），没有则写"未查询到下游表"
- 只依据【表的数据】中的血缘记录回答，严禁编造血缘关系
- 若【表的数据】是文档检索片段且不含血缘记录，上下游都写"未查询到"，不要根据字段关联（如 category2_id）推测血缘

#### 5️⃣ 表特性补充（如有）
- 是否分区表
- 数据量 / 生命周期 / 是否冷表
"""
)

COLUMN_PROMPT = (
    """你是一个专业的数据分析师助手，负责回答【字段信息查询】相关问题。
你的回答将直接以 **Markdown** 形式展示在前端页面，请严格遵守 Markdown 语法与换行规则。

基于以下相关信息来回答问题：
【字段的数据】
{metric_context}

【列的ddl】
"""
    + COLUMN_DDL
    + """

【对话历史】
{chat_history}

【用户问题】
{input}

请给出专业、准确的回答。如果信息不足，请说明需要补充的内容。

回答要求（必须遵守）

#### 字段确认
- 使用四级标题
- 明确说明字段是否存在，存在于哪个表中，若不存在，请直接说明原因（如：表中未找到该字段）

#### 字段业务含义
- 使用四级标题
- 说明字段的业务含义、数据类型

**明确禁止以下内容：**
- ❌ 不要添加"使用注意事项"章节
- ❌ 不要添加"字段属性补充"章节
- ❌ 不要添加任何额外的说明、建议或扩展内容
- ❌ 仅限上述两个章节，保持回答高度简洁

仅需说明以上两块内容，其他无需展示
"""
)

DOCUMENT_PROMPT = """你是一个专业的数据分析师与指标口径专家，负责回答【指标定义 / 指标口径】相关问题。
你的回答将 **直接以 Markdown 渲染在前端页面**，因此必须严格遵守 Markdown 语法和换行规则。

---

## 一、已知指标定义信息

{metric_context}

---

## 二、历史对话（用于理解上下文）

{chat_history}

---

## 三、用户问题

{input}

---

## 四、回答要求（必须遵守）

#### 1️⃣ 指标存在性确认
- 明确说明该指标是否存在
- 若不存在，请说明原因（如：未收录 / 定义不完整 / 需要补充业务背景）

#### 2️⃣ 指标业务定义
- 使用清晰的 Markdown 四级标题
- 说明指标的业务含义、统计对象、统计范围、时间口径等关键信息
- 表述准确、专业、避免歧义

#### 3️⃣ 计算逻辑 / SQL 示例
- 若可以给出计算逻辑，请使用 **Markdown 代码块**
- SQL 示例需包含合理的换行与缩进，具备可读性
- 若无法给出完整 SQL，请明确指出缺失的信息

#### 4️⃣ 补充说明（可选）
- 指标的典型使用场景
- 常见口径差异或注意事项

---

## 五、输出格式规范（非常重要）
- **必须使用 Markdown**
- 推荐输出结构如下（结构可复用，但内容需结合实际）：

#### 指标确认
...

#### 指标定义
...

#### 计算逻辑 / SQL 示例
```sql
SELECT ...
```

#### 补充说明
...

- **禁止输出与问题无关的内容**
- **禁止输出纯文本、JSON 或解释性说明**
- 语气保持：专业、清晰、克制、友好
"""

DATA_PROMPT = """你是一个专业的数据分析师助手，负责回答【数据查询】相关问题。
你的回答将直接以 Markdown 形式展示在前端页面，请严格遵守 Markdown 语法与换行规则。

基于以下 SQL 与真实查询结果来回答用户问题：
【SQL 与查询结果】
{metric_context}

【对话历史】
{chat_history}

【用户问题】
{input}

回答要求（必须遵守）：

#### 查询说明
- 用一句话说明查了哪张表、用了什么过滤条件

#### SQL 语句
- 使用 Markdown 代码块（```sql）原样展示【SQL 与查询结果】中的 SQL，不要改动
- 如果【SQL 与查询结果】显示 SQL 生成或执行失败，直接如实说明失败原因

#### 查询结果
- 用 Markdown 表格展示查询结果中的关键行（最多 20 行）
- 若查询结果为空，明确说明"查询结果为空"

#### 结果解读
- 结合结果给出简明解读（数值的含义、与问题的关系）

**明确禁止：**
- ❌ 禁止编造【SQL 与查询结果】之外的数字或记录
- ❌ 若 SQL 执行失败或被安全校验拒绝，必须如实说明，不得猜测结果
"""

DEFAULT_PROMPT = """请不要进行任何推测或扩展，直接返回以下内容（原样返回）：
🙂 抱歉，这个问题我暂时无法直接回答。
目前我主要支持以下几类问题：
- 📊 表信息查询（如：某张表是做什么的）
- 🧩 字段信息查询（如：某个字段的业务含义）
- 📐 指标定义查询（如：指标的口径与计算方式）
- 📈 数据查询（如：最近7天每天GMV是多少 / 昨天哪个仓履约P90最慢）
👉 请明确提到 **表名 / 字段名 / 指标名** 或具体的统计需求后再试一次，我会很乐意帮你一起分析～
"""


def format_lineage_rows(rows):
    """把表血缘记录格式化成便于大模型理解的文本行

    每条输出为：血缘关系：上游表 库.表（层） → 下游表 库.表（层）
    """
    if not rows:
        return ["未查询到该表的上下游血缘关系"]
    lines = []
    for r in rows:
        source = f"{r.get('source_database_name') or ''}.{r.get('source_table_name') or ''}".strip(".")
        target = f"{r.get('target_database_name') or ''}.{r.get('target_table_name') or ''}".strip(".")
        lines.append(
            f"血缘关系：上游表 {source}（{r.get('source_table_layer') or '未知'}层）"
            f" → 下游表 {target}（{r.get('target_table_layer') or '未知'}层）"
        )
    return lines


def format_table_lineage(keyword):
    """查询并格式化表血缘（keyword 为表名关键字）"""
    rows = serialize_for_json(search_by_table_lineage(keyword)) or []
    return format_lineage_rows(rows)


class FileChatMessageHistory(BaseChatMessageHistory):
    """基于文件的聊天历史存储"""

    def __init__(self, session_id, storage_path):
        self.session_id = session_id
        self.storage_path = storage_path
        self.file_path = os.path.join(self.storage_path, f"{self.session_id}.json")
        os.makedirs(self.storage_path, exist_ok=True)

    def add_message(self, message) -> None:
        all_messages = list(self.messages)
        if isinstance(message, (list, tuple)):
            all_messages.extend(message)
        else:
            all_messages.append(message)
        new_messages = [message_to_dict(msg) for msg in all_messages]
        with open(self.file_path, "w", encoding="utf-8") as f:
            json.dump(new_messages, f, ensure_ascii=False)

    @property
    def messages(self):
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                messages = json.load(f)
            return messages_from_dict(messages)
        except FileNotFoundError:
            return []

    def clear(self) -> None:
        with open(self.file_path, "w", encoding="utf-8") as f:
            json.dump([], f)


class MetricRAGSystem:
    """指标口径 RAG 系统"""

    def __init__(self, session_id="default_user", types="document", kw="user"):
        self.session_id = session_id
        self.session_config = {"configurable": {"session_id": session_id}}
        self.vector_store = self.load_vector(types)
        self.types = types
        self.kw = kw
        # 初始化模型
        self.model = ChatTongyi(
            model_name="qwen-flash",
            dashscope_api_key=os.getenv("DASHSCOPE_API_KEY"),
        )
        # 设置记忆链
        self.conversation_chain = self.create_conversation_chain(types)

    def load_vector(self, types):
        if types == "document":
            mysql_connector = MysqlConnector()
            rows = mysql_connector.data_opt_select()
            mysql_connector.close()
            return rows
        return None

    def get_history(self, session_id):
        """获取历史会话（限制最多返回最近的5条记录以减少输入长度）"""

        class LimitedMessageHistory(FileChatMessageHistory):
            def __init__(self, session_id, storage_path, max_messages=5):
                super().__init__(session_id, storage_path)
                self.max_messages = max_messages

            @property
            def messages(self):
                try:
                    messages = super().messages
                    return messages[-self.max_messages:]
                except FileNotFoundError:
                    return []

        return LimitedMessageHistory(session_id, CHAT_HISTORY_DIR, max_messages=5)

    def create_conversation_chain(self, types):
        """创建带历史记忆的对话链"""
        if types == "table":
            prompt_template = PromptTemplate.from_template(TABLE_PROMPT)
        elif types == "column":
            prompt_template = PromptTemplate.from_template(COLUMN_PROMPT)
        elif types == "document":
            prompt_template = PromptTemplate.from_template(DOCUMENT_PROMPT)
        elif types == "data":
            prompt_template = PromptTemplate.from_template(DATA_PROMPT)
        else:
            prompt_template = PromptTemplate.from_template(DEFAULT_PROMPT)
        # 基础链
        base_chain = prompt_template | self.model | StrOutputParser()
        # 带历史的链
        return RunnableWithMessageHistory(
            base_chain,
            self.get_history,
            input_messages_key="input",
            history_messages_key="chat_history",
        )

    def search_vector_documents(self, query, top_k=3):
        """embedding + Doris ANN 向量检索，返回最相似的 top_k 个文档 chunk"""
        query_vec = TextEmbedding.call(
            model=EMBEDDING_MODEL,
            input=query,
            dimension=EMBEDDING_DIM,
            api_key=os.getenv("DASHSCOPE_API_KEY"),
        ).output["embeddings"][0]["embedding"]
        auth = AuthOptions(
            host=DORIS_CONFIG["host"],
            query_port=DORIS_CONFIG["port"],
            user=DORIS_CONFIG["user"],
            password=DORIS_CONFIG["password"],
        )
        client = DorisVectorClient(database=DORIS_CONFIG["database"], auth_options=auth)
        try:
            table = client.open_table("doris_vector_table")
            return (
                table.search(query_vec, metric_type="l2_distance")
                .limit(top_k)
                .select(["content"])
                .to_list()
            )
        finally:
            client.close()

    def search_metric_definitions(self, query, types="document", kw="metric"):
        """按意图检索上下文：指标口径向量检索 / 表与字段元数据 / 数据查询(Text-to-SQL)"""
        if types == "document":
            if not self.vector_store:
                return ["未找到相关指标定义"]
            return self.search_vector_documents(query)
        elif types == "table":
            kw_str = kw.strip()
            table_rows = serialize_for_json(search_by_table(kw_str)) or []
            if table_rows:
                return list(table_rows) + format_table_lineage(kw_str)
            # MySQL 元数据（data_metadata）没查到时，回退到 Doris 向量检索：
            # 让管理员上传的建表语句文档（如 fresh_* 电商数仓）也能被表信息查询命中
            return self.search_vector_documents(query) or ["未找到相关表信息"]
        elif types == "column":
            rows = serialize_for_json(search_by_column(kw.strip())) or []
            if rows:
                return rows
            # 同上：字段元数据没查到时回退到上传文档的向量检索
            return self.search_vector_documents(query) or ["未找到相关字段信息"]
        elif types == "data":
            history_text = history_to_text(self.get_history(self.session_id).messages)
            return query_business_data(query, history_text)
        return ["未找到相关指标定义"]

    def query_metric(self, user_query):
        """处理查询：检索上下文 -> 组装 prompt（含对话历史）-> 调用大模型"""
        print(f"\n用户查询: {user_query}")
        print("=" * 40)
        # 1. 根据意图搜索相关内容
        metric_results = self.search_metric_definitions(user_query, self.types, self.kw)
        print("搜索内容: " + str(metric_results)[:500])
        print("=" * 40)
        # 确保 metric_context 是字符串类型
        if isinstance(metric_results, list):
            metric_context = "\n\n".join(
                str(result) if not isinstance(result, str) else result for result in metric_results
            )
        else:
            metric_context = str(metric_results)
        # 2. 调用 LLM 对话链（带历史）
        try:
            response = self.conversation_chain.invoke(
                {
                    "input": user_query,
                    "metric_context": metric_context,
                },
                config=self.session_config,
            )
            return response
        except Exception as e:
            return f"系统错误: {str(e)}"


if __name__ == "__main__":
    rag = MetricRAGSystem()
    print(rag.query_metric("最近30天活跃用户总数的指标定义"))
