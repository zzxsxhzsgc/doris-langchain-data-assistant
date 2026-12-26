#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""极简版意图识别系统（对应项目文档 intent_recognition.py）

直接构造查询字符串，不使用 PromptTemplate：
用户输入 query（附最近对话历史，用于识别「那昨天呢」这类省略式追问）-> qwen-flash 识别「意图类型:关键词」->
- 表信息查询  -> MySQL 元数据模糊匹配（含表血缘）
- 列信息查询  -> MySQL 元数据模糊匹配
- 指标定义查询 -> embedding + Doris 向量检索 + RAG
- 数据查询    -> Text-to-SQL：生成 SQL -> 只读校验 -> MySQL 示例数仓执行（融合 SQLBot 智能问数）
- 其他        -> 固定引导话术
"""
import json
import os
import sys

from langchain_community.chat_models.tongyi import ChatTongyi

import config  # noqa: F401  触发 .env 加载
from rag import CHAT_HISTORY_DIR, MetricRAGSystem

# Windows 控制台默认 GBK，模型输出/检索内容里的符号（如特殊减号、emoji）可能无法编码；
# 只做错误替换，避免 print 抛 UnicodeEncodeError 把正常请求打断。
try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

model = ChatTongyi(
    model_name="qwen-flash",
    dashscope_api_key=os.getenv("DASHSCOPE_API_KEY"),
)

# 固定兜底话术的前缀：本身不含查询主题，拼进意图识别上下文只会造成干扰
FALLBACK_PREFIX = "🙂 抱歉"


def load_recent_history(user_id, max_messages=6):
    """读取该用户最近的对话历史（过滤固定兜底话术），格式化为「角色: 内容」文本行"""
    path = os.path.join(CHAT_HISTORY_DIR, f"{user_id}.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            messages = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    lines = []
    for msg in messages:
        content = str(msg.get("data", {}).get("content", "")).strip()
        if not content or content.startswith(FALLBACK_PREFIX):
            continue
        role = "用户" if msg.get("type") == "human" else "助手"
        lines.append(f"{role}: {content[:200]}")
    return lines[-max_messages:]


def build_query_prompt(query: str, history_lines=None) -> str:
    history_block = ""
    if history_lines:
        history_block = (
            "【对话历史（仅用于理解“那昨天呢”这类省略式追问的主题，不要把历史内容当作本次问题）】\n"
            + "\n".join(history_lines)
            + "\n"
        )
    return f"""你是一个数据平台的「意图识别器」，只负责识别用户查询的意图类型，并提取一个关键词。不要解释，不要输出多余内容。
【意图类型定义】
- 表信息查询：用户想查询某张表的基本信息
- 列信息查询：用户想查询某个字段/列的含义或信息
- 指标定义查询：用户想查询某个指标的定义或口径（怎么定义、怎么算）
- 数据查询：用户想查询具体的数据结果（多少人、多少条、总金额、每天趋势等需要算出数值的问题）
- 其他：无法明确归类到以上类型
【识别规则】
1. 若用户输入中主要关注“表 xxx / xxx 表 / 表名是 xxx / xxx 这张表”等
     → 意图类型 = 表信息查询，关键词 = 表名
2. 若用户输入中主要关注“字段 xxx / xxx 字段 / 列 xxx / 字段含义”等
     → 意图类型 = 列信息查询，关键词 = 字段名
3. 若用户输入中主要关注“xxx 指标定义 / xxx 指标怎么算 / xxx 指标口径”等（问口径定义，不需要具体数字）
     → 意图类型 = 指标定义查询，关键词 = 指标名
4. 若用户输入中主要关注“最近N天有多少 / 总数是多少 / 每天的趋势 / 统计一下”等（要具体的数值结果）
     → 意图类型 = 数据查询，关键词 = 统计描述
    注意区分：问“支付GMV 怎么算”是指标定义查询；问“昨天的支付GMV 是多少”是数据查询
5. 若用户输入是省略式追问（如“那昨天呢 / 今天呢 / 换成上个月 / 再看下各渠道”等，本身没提到表名、字段名、指标名）：
     结合【对话历史】里上一轮问题的主题判断意图类型与关键词；
     例如上一轮在查具体数值（多少人、多少条、趋势、留存率等），追问仍然属于 数据查询
6. 若无法明确判断
     → 意图类型 = 其他，关键词 = default
【输出格式（严格遵守），仅包括以下两个字段的值，比如 指标定义查询:支付GMV / 数据查询:昨天GMV】
  意图类型:关键词
{history_block}【用户查询】{query}"""


def parse_intent(content: str):
    """把模型输出解析成 (意图类型, 关键词)，容忍中文冒号/星号/多余空白等常见噪声"""
    text = (content or "").strip().replace("：", ":").replace("*", "")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    target = lines[0] if lines else ""
    if ":" not in target:
        # 第一行没有冒号就看全文
        target = text
    if ":" not in target:
        return "其他", "default"
    intent, keyword = target.split(":", 1)
    intent = intent.strip()
    keyword = keyword.strip().strip('"').strip("'").strip("。 .").strip()
    if not keyword or keyword.lower() == "default":
        return intent or "其他", "default"
    return intent, keyword


def execute(query, user_id):
    """意图识别 -> 分派到对应的检索路径 -> 返回大模型回答"""
    prompt = build_query_prompt(query, load_recent_history(user_id))
    response = model.invoke(prompt)
    content = response.content if hasattr(response, "content") else str(response)
    try:
        intent, keyword = parse_intent(content)
        print(f"意图识别原始输出: {content!r}")
        print(f"解析结果: 意图={intent}, 关键词={keyword}")
        # 确定类型
        if "表信息查询" in intent:
            types = "table"
        elif "列信息查询" in intent:
            types = "column"
        elif "指标定义查询" in intent:
            types = "document"
        elif "数据查询" in intent:
            types = "data"
        else:
            types = "default"
            keyword = "default"
        rag_system = MetricRAGSystem(str(user_id), types, keyword)
        return rag_system.query_metric(query)
    except Exception as e:
        # 不要吞掉异常换成"无法理解您的问题"——那是误导(比如 Doris 查询失败)，抛给上层由 /api/chat 返回真实错误
        print(f"意图识别错误: {str(e)}")
        raise


if __name__ == "__main__":
    response = execute("dwd_user_login_di表是什么含义", "001")
    print(response)
