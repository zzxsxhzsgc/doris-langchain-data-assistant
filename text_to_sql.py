#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Text-to-SQL 数据查询模块（融合 SQLBot 的「智能问数」思路）

流程：用户问题 -> qwen-flash 结合「表结构 DDL + 口径示例 SQL + 最近对话历史」生成 MySQL SELECT
      -> 只读安全校验（仅允许单条 SELECT/WITH，禁止写操作与多语句）
      -> 在 MySQL 示例数仓（dwd / dws，见 sql/03_mysql_warehouse_data.sql）执行
      -> 执行报错时把报错反馈给模型修正一次（SQLBot 的 self-correction 思路）
      -> 返回「生成的 SQL + Markdown 结果表」文本，交给最终回答链（DATA_PROMPT）组织回答
"""
import os
import re

import mysql.connector
from langchain_community.chat_models.tongyi import ChatTongyi

import config  # noqa: F401  触发 .env 加载
from config import DB_CONFIG_WAREHOUSE

# 结果最多展示给模型/用户的行数
MAX_ROWS = 20

# 可供查询的示例数仓表结构（与 data/knowledge/index_define.md 的指标口径对应）
WAREHOUSE_DDL = """CREATE TABLE `dwd`.`dwd_user_login_di` (
  `user_id` bigint NOT NULL COMMENT '用户唯一ID',
  `login_date` date NOT NULL COMMENT '登录日期',
  `login_ts` datetime COMMENT '登录时间戳'
) COMMENT='用户每日登录事实表';

CREATE TABLE `dws`.`dws_user_behavior_1d` (
  `user_id` bigint NOT NULL COMMENT '用户ID',
  `behavior_cnt` int NOT NULL COMMENT '当日行为次数（浏览、点击、登录等）',
  `stat_date` date NOT NULL COMMENT '统计日期'
) COMMENT='用户日行为宽表';

CREATE TABLE `dwd`.`dwd_payment_fact_di` (
  `order_id` varchar(32) NOT NULL COMMENT '订单ID',
  `user_id` bigint NOT NULL COMMENT '用户ID',
  `pay_date` date NOT NULL COMMENT '支付日期',
  `pay_status` varchar(16) NOT NULL COMMENT '支付状态：SUCCESS-支付成功，FAILED-支付失败',
  `pay_amount` decimal(12,2) NOT NULL COMMENT '实付金额（元）',
  `pay_ts` datetime COMMENT '支付时间'
) COMMENT='支付事实表';"""

# 口径与示例 SQL 校准（对应 index_define.md，相当于 SQLBot 的「SQL 示例校准」）
SQL_EXAMPLES = """-- 近7天用户总数
SELECT COUNT(DISTINCT user_id) AS user_cnt_7d
FROM dwd.dwd_user_login_di
WHERE login_date BETWEEN DATE_SUB(CURDATE(), INTERVAL 6 DAY) AND CURDATE();

-- 最近30天活跃用户总数
SELECT COUNT(DISTINCT user_id) AS active_user_cnt_30d
FROM dws.dws_user_behavior_1d
WHERE stat_date BETWEEN DATE_SUB(CURDATE(), INTERVAL 29 DAY) AND CURDATE()
  AND behavior_cnt > 0;

-- 日活跃用户数（DAU）
SELECT COUNT(DISTINCT user_id) AS dau
FROM dws.dws_user_behavior_1d
WHERE stat_date = CURDATE() AND behavior_cnt > 0;

-- 支付金额（GMV）
SELECT SUM(pay_amount) AS gmv
FROM dwd.dwd_payment_fact_di
WHERE pay_date BETWEEN DATE_SUB(CURDATE(), INTERVAL 6 DAY) AND CURDATE()
  AND pay_status = 'SUCCESS';"""

SQLGEN_PROMPT = """你是一个 MySQL 数据分析师，负责把用户问题改写成一条可直接执行的 MySQL 查询（只读 SELECT）。

【可用的表结构】
{ddl}

【口径说明与示例 SQL（请参考其口径与写法）】
{examples}

【规则】
1. 只输出一条 MySQL SELECT 语句（可用 WITH），禁止任何写操作（INSERT/UPDATE/DELETE/DROP/ALTER 等）
2. 表名用「库名.表名」完整写法，如 dwd.dwd_user_login_di
3. 日期一律相对今天计算：使用 CURDATE() / DATE_SUB(CURDATE(), INTERVAL n DAY) / DATE_FORMAT(...)
4. 口径约定：「活跃」需 behavior_cnt > 0；「支付成功」需 pay_status = 'SUCCESS'
5. 聚合列给可读的英文别名；明细查询可能返回很多行时加 LIMIT 50
6. 只输出 SQL 本身，不要任何解释或多余文字
{history_block}
【用户问题】{query}"""

# 只读安全校验的关键字黑名单（按单词匹配，不会误伤 update_time 这类列名）
FORBIDDEN_KEYWORDS = {
    "insert", "update", "delete", "drop", "alter", "truncate", "create",
    "grant", "revoke", "rename", "call", "load", "outfile", "dumpfile",
    "load_file", "into",
}

model = ChatTongyi(
    model_name="qwen-flash",
    dashscope_api_key=os.getenv("DASHSCOPE_API_KEY"),
)


def history_to_text(messages, max_messages=5):
    """把 LangChain 消息列表转成纯文本（供 SQL 生成理解「那昨天呢」这类追问）"""
    lines = []
    for msg in messages[-max_messages:]:
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        # 跳过固定兜底话术：不含查询主题，只有噪音；助手回答放宽到 500 字以保留完整 SQL
        if content.startswith("🙂 抱歉"):
            continue
        role = "用户" if getattr(msg, "type", "") == "human" else "助手"
        lines.append(f"{role}: {content[:500]}")
    return "\n".join(lines)


def build_sqlgen_prompt(query, history_text=""):
    history_block = ""
    if history_text and history_text.strip():
        history_block = f"\n【对话历史（用于理解指代，如“那昨天呢”）】\n{history_text}\n"
    return SQLGEN_PROMPT.format(
        ddl=WAREHOUSE_DDL,
        examples=SQL_EXAMPLES,
        history_block=history_block,
        query=query,
    )


def extract_sql(text):
    """从大模型输出里提取 SQL：优先取 ```sql 代码块，否则取整段文本，去掉尾部引号/分号"""
    content = text or ""
    m = re.search(r"```(?:sql|mysql)?\s*(.*?)```", content, flags=re.S | re.I)
    sql = (m.group(1) if m else content).strip()
    if sql.lower().startswith("sql\n"):
        sql = sql[4:].strip()
    return sql.strip().strip("`").strip().rstrip(";").strip()


def is_safe_select(sql):
    """只读安全校验：仅允许单条 SELECT / WITH 语句，禁止写操作与多语句"""
    s = (sql or "").strip()
    if not s:
        return False
    # 先去掉注释，避免用注释绕过校验
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S)
    s = re.sub(r"--[^\n]*", " ", s)
    s = s.strip().rstrip(";").strip()
    if not s or ";" in s:
        return False
    low = s.lower()
    if not re.match(r"^(select|with)\b", low):
        return False
    tokens = set(re.findall(r"[a-z_]+", low))
    return not (tokens & FORBIDDEN_KEYWORDS)


def enforce_limit(sql, max_rows=200):
    """SQL 里没有 LIMIT 时补一个上限，防止一次拉回过多数据"""
    if re.search(r"\blimit\b", sql, flags=re.I):
        return sql
    return f"{sql} LIMIT {max_rows}"


def generate_sql(user_query, history_text=""):
    """调用 qwen-flash 生成 SQL（返回纯 SQL 字符串）"""
    prompt = build_sqlgen_prompt(user_query, history_text)
    response = model.invoke(prompt)
    content = response.content if hasattr(response, "content") else str(response)
    return extract_sql(content)


def fix_sql(user_query, bad_sql, error_msg, history_text=""):
    """SQL 执行报错后，把报错反馈给模型修正一次"""
    prompt = build_sqlgen_prompt(user_query, history_text)
    prompt += (
        f"\n\n【上一次生成的 SQL】\n{bad_sql}\n"
        f"【MySQL 报错信息】\n{error_msg}\n"
        "请根据报错修正 SQL，仍然只输出一条可执行的 SELECT 语句。"
    )
    response = model.invoke(prompt)
    content = response.content if hasattr(response, "content") else str(response)
    return extract_sql(content)


def run_sql(sql):
    """在 MySQL 示例数仓上执行只读 SQL，返回 (列名列表, 行列表)"""
    conn = mysql.connector.connect(charset="utf8mb4", **DB_CONFIG_WAREHOUSE)
    cursor = conn.cursor()
    try:
        cursor.execute(sql)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        rows = cursor.fetchmany(MAX_ROWS + 1)
        return columns, rows
    finally:
        cursor.close()
        conn.close()


def _fmt_cell(value):
    if value is None:
        return ""
    return str(value).replace("|", "\\|").replace("\n", " ")


def format_result_table(columns, rows):
    """把查询结果转成 Markdown 表格文本（最多展示 MAX_ROWS 行）"""
    if not columns:
        return "（该语句没有返回结果集）"
    if not rows:
        return "查询成功，但结果为空（0 行）。"
    lines = [
        "| " + " | ".join(str(c) for c in columns) + " |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]
    for row in rows[:MAX_ROWS]:
        lines.append("| " + " | ".join(_fmt_cell(v) for v in row) + " |")
    if len(rows) > MAX_ROWS:
        lines.append(f"\n（结果超过 {MAX_ROWS} 行，仅展示前 {MAX_ROWS} 行）")
    return "\n".join(lines)


def query_business_data(user_query, history_text=""):
    """数据查询主流程：生成 SQL -> 只读校验 -> 执行（报错修正一次）-> 返回上下文文本列表"""
    sql = generate_sql(user_query, history_text)
    if not sql:
        return ["未能生成 SQL。"]
    if not is_safe_select(sql):
        return [f"生成的 SQL 未通过只读安全校验（仅允许单条 SELECT），已拒绝执行：\n{sql}"]

    try:
        columns, rows = run_sql(enforce_limit(sql))
    except mysql.connector.Error as e:
        error_msg = str(e)
        print(f"首次 SQL 执行失败: {error_msg}，尝试让模型修正...")
        fixed_sql = fix_sql(user_query, sql, error_msg, history_text)
        if not is_safe_select(fixed_sql):
            return [f"SQL 执行失败：{error_msg}\n\n修正后的 SQL 未通过只读安全校验：{fixed_sql}"]
        try:
            columns, rows = run_sql(enforce_limit(fixed_sql))
            sql = fixed_sql
        except mysql.connector.Error as e2:
            return [f"SQL 执行失败：{error_msg}\n\n修正后的 SQL 仍执行失败：{e2}"]

    result_table = format_result_table(columns, rows)
    return [f"生成的 SQL：\n```sql\n{sql}\n```", f"查询结果：\n{result_table}"]


if __name__ == "__main__":
    for line in query_business_data("最近7天一共有多少用户登录过？"):
        print(line)
