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
from fresh_ads_schema import ddl_for_prompt

# 结果最多展示给模型/用户的行数
MAX_ROWS = 20

# 可供查询的数仓表结构：生鲜前置仓数仓 ADS 层 9 张报表（见 fresh_ads_schema.py）
# 数据由 scripts/load_fresh_ads.py 从 data/fresh_ads_raw/*.tsv 导入 MySQL fresh_ads 库
WAREHOUSE_DDL = ddl_for_prompt()

# 口径与示例 SQL 校准（口径来自生鲜数仓 BI 看板 README；数据范围 2026-11-19 ~ 2026-12-19）
SQL_EXAMPLES = """-- 近7天 GMV 日趋势（GMV=SUM(gmv_amount)，退款不回冲；净GMV=SUM(net_gmv_amount)）
SELECT dt,
       ROUND(SUM(gmv_amount), 2) AS gmv,
       ROUND(SUM(net_gmv_amount), 2) AS net_gmv
FROM fresh_ads.ads_trade_gmv_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt)
GROUP BY dt
ORDER BY dt;

-- 近7天各仓 GMV 排名（窗口函数 RANK）
SELECT warehouse_name,
       ROUND(SUM(gmv_amount), 2) AS gmv,
       RANK() OVER (ORDER BY SUM(gmv_amount) DESC) AS rnk
FROM fresh_ads.ads_trade_gmv_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_trade_gmv_dt)
GROUP BY warehouse_id, warehouse_name
ORDER BY gmv DESC;

-- 近7天各仓履约时效（P90 按签收单量加权；准时率 = 1 - SUM(超时单)/SUM(签收单)）
SELECT warehouse_name,
       ROUND(SUM(p90_total_duration * sign_order_count) / SUM(sign_order_count), 2) AS p90_weighted,
       ROUND(1 - SUM(timeout_order_count) / SUM(sign_order_count), 4) AS on_time_rate
FROM fresh_ads.ads_fulfill_timeliness_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_fulfill_timeliness_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_fulfill_timeliness_dt)
GROUP BY warehouse_id, warehouse_name
ORDER BY p90_weighted DESC;

-- 近7天各品类损耗率（损耗率 = SUM(scrap_amount) / SUM(inbound_amount)）
SELECT category1_name,
       ROUND(SUM(scrap_amount) / NULLIF(SUM(inbound_amount), 0), 4) AS loss_rate
FROM fresh_ads.ads_loss_rate_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_loss_rate_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_loss_rate_dt)
GROUP BY category1_id, category1_name
ORDER BY loss_rate DESC;

-- 近7天各仓缺货率与周转天数（缺货率 = SUM(out_of_stock_sku_count)/SUM(sku_count)；周转 = SUM(avg_stock_amount)/SUM(out_amount)）
SELECT warehouse_name,
       ROUND(SUM(out_of_stock_sku_count) / NULLIF(SUM(sku_count), 0), 4) AS out_of_stock_rate,
       ROUND(SUM(avg_stock_amount) / NULLIF(SUM(out_amount), 0), 2) AS turnover_days
FROM fresh_ads.ads_inventory_turnover_dt
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_inventory_turnover_dt), INTERVAL 6 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_inventory_turnover_dt)
GROUP BY warehouse_id, warehouse_name
ORDER BY out_of_stock_rate DESC;

-- 近30天各仓平均综合评分
SELECT warehouse_name, ROUND(AVG(performance_score), 2) AS avg_score
FROM fresh_ads.ads_warehouse_performance
WHERE dt BETWEEN DATE_SUB((SELECT MAX(dt) FROM fresh_ads.ads_warehouse_performance), INTERVAL 29 DAY)
             AND (SELECT MAX(dt) FROM fresh_ads.ads_warehouse_performance)
GROUP BY warehouse_id, warehouse_name
ORDER BY avg_score DESC;"""

SQLGEN_PROMPT = """你是一个 MySQL 数据分析师，负责把用户问题改写成一条可直接执行的 MySQL 查询（只读 SELECT）。

【可用的表结构（全部在 fresh_ads 库）】
{ddl}

【数据范围与口径说明】
- 数据日期 dt 为 DATE 类型，范围 2026-11-19 ~ 2026-12-19；所有"最近 N 天 / 今天 / 昨天"都以表里的最新日期为基准：
  用 (SELECT MAX(dt) FROM fresh_ads.表名) 做锚点，禁止使用 CURDATE()、NOW() 等当前系统时间。
- GMV = SUM(gmv_amount)（支付成功订单金额，退款不回冲）；净 GMV = SUM(net_gmv_amount)；
  客单价 = SUM(gmv_amount) / SUM(payment_order_count)（仓级也可用 ads_warehouse_performance.avg_order_amount）；
- 准时率 = 1 - SUM(timeout_order_count) / SUM(sign_order_count)；多天仓级 P90 时长按签收单量加权：
  SUM(p90_total_duration * sign_order_count) / SUM(sign_order_count)；
- 缺货率 = SUM(out_of_stock_sku_count) / SUM(sku_count)；售罄率 = SUM(sold_out_sku_count) / SUM(sku_count)；
  损耗率 = SUM(scrap_amount) / SUM(inbound_amount)；周转天数 = SUM(avg_stock_amount) / SUM(out_amount)；
  综合评分 = AVG(performance_score)；
- ads_trade_funnel_dt 中 warehouse_id 为 NULL 的行是当日汇总行，按仓分析时加 warehouse_id IS NOT NULL；
- ads_user_retention 的 user_type = 'all' 表示全量用户行。

【口径示例 SQL（请参考其口径、日期锚定与写法）】
{examples}

【规则】
1. 只输出一条 MySQL SELECT 语句（可用 WITH），禁止任何写操作（INSERT/UPDATE/DELETE/DROP/ALTER 等）
2. 表名用「库名.表名」完整写法，如 fresh_ads.ads_trade_gmv_dt
3. "最近 N 天" = dt 在 [最新日期 - (N-1), 最新日期] 之间；"昨天" = 最新日期 - 1 天
4. 聚合列给可读的英文别名；日期类问题明确排序（如 ORDER BY dt）；明细查询可能返回很多行时加 LIMIT 50
5. 取排名前 N 直接用 ORDER BY 指标 LIMIT N；MySQL 不允许在 WHERE/HAVING 中引用窗口函数或 SELECT 别名，
   若必须先算 RANK 再筛选，请写成子查询：SELECT * FROM (SELECT ..., RANK() OVER (...) AS rnk FROM ... GROUP BY ...) t WHERE rnk <= N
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
    for line in query_business_data("最近7天每天GMV是多少？"):
        print(line)
