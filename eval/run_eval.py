#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最小评测脚本：25 题覆盖 意图识别 / 找表 / 找字段 / 指标口径 / Text-to-SQL 数据查询。

用法（项目根目录）：
    python eval/run_eval.py

评测口径：
  - 意图准确率：qwen-flash 意图识别输出（与在线链路同一个 prompt / 解析函数）与期望意图一致
  - 找表 / 找字段命中率：按意图识别出的关键词走检索上下文，上下文中出现期望的表名 / 字段名
  - 指标口径 Hit@3：问题 embedding 后 Doris ANN 检索 top-3 chunk，含期望的指标标题
  - 数据查询：
      Valid SQL 率 = 生成了 SQL、通过只读校验并成功执行
      Execution Accuracy = 生成 SQL 的执行结果与 golden SQL 的执行结果一致
        （结果集按多行比较，顺序无关；Decimal 四舍五入到 2 位，容差 0.011；
         若生成 SQL 多出尾列（如排名列 rnk），截断到 golden 列数后比较——在报告中注明）
  - 时延：每题实际调用耗时（不含 golden SQL 执行）

输出：eval/report.md、eval/report.json
"""
import datetime
import json
import logging
import os
import sys
import time
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:  # noqa: BLE001
    pass

import config  # noqa: F401,E402  触发 .env 加载

logging.getLogger("datasource").setLevel(logging.WARNING)

from intent_recognition import build_query_prompt, model as intent_model, parse_intent  # noqa: E402
from rag import MetricRAGSystem  # noqa: E402
from text_to_sql import (  # noqa: E402
    enforce_limit,
    extract_sql,
    fix_sql,
    generate_sql,
    is_safe_select,
    run_sql,
)

EVAL_DIR = os.path.join(str(ROOT), "eval")
QUESTIONS_FILE = os.path.join(EVAL_DIR, "questions.jsonl")
REPORT_MD = os.path.join(EVAL_DIR, "report.md")
REPORT_JSON = os.path.join(EVAL_DIR, "report.json")

INTENT_TYPE_MAP = {
    "表信息查询": "table",
    "列信息查询": "column",
    "指标定义查询": "document",
    "数据查询": "data",
}


def classify_intent(query):
    """与 intent_recognition.execute 相同的意图识别调用与解析（不带历史）"""
    prompt = build_query_prompt(query, [])
    response = intent_model.invoke(prompt)
    content = response.content if hasattr(response, "content") else str(response)
    intent, keyword = parse_intent(content)
    types = "default"
    for name, t in INTENT_TYPE_MAP.items():
        if name in intent:
            types = t
            keyword = keyword if keyword else "default"
            if types == "default":
                keyword = "default"
            break
    if types == "default":
        keyword = "default"
    return types, keyword, content


def norm_value(v):
    if isinstance(v, Decimal):
        return round(float(v), 2)
    if isinstance(v, float):
        return round(v, 2)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return str(v)[:10]
    return v


def norm_rows(rows, width=None):
    out = []
    for r in rows:
        vals = [norm_value(x) for x in r]
        if width is not None and len(vals) > width:
            vals = vals[:width]
        out.append(tuple(vals))
    return sorted(out, key=lambda t: tuple("" if x is None else str(x) for x in t))


def rows_equal(golden_rows, gen_rows, tol=0.011):
    if len(golden_rows) != len(gen_rows):
        return False
    for rg, re_ in zip(golden_rows, gen_rows):
        if len(rg) != len(re_):
            return False
        for a, b in zip(rg, re_):
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                if abs(float(a) - float(b)) > tol:
                    return False
            elif str(a) != str(b):
                return False
    return True


def eval_one(q):
    started = time.time()
    types, keyword, raw_intent = classify_intent(q["query"])
    detail = {
        "id": q["id"],
        "category": q["category"],
        "query": q["query"],
        "expected_intent": q["intent"],
        "pred_intent": types,
        "keyword": keyword,
        "intent_ok": types == q["intent"],
        "ok": None,
        "elapsed": None,
    }

    if q["intent"] == "table":
        rag = MetricRAGSystem("eval_user", "table", keyword)
        ctx = rag.search_metric_definitions(q["query"], "table", keyword)
        ctx_text = "\n".join(str(x) for x in ctx)
        detail["ok"] = all(t in ctx_text for t in q["expected_tables"])
        detail["hit_detail"] = [t for t in q["expected_tables"] if t not in ctx_text]
    elif q["intent"] == "column":
        rag = MetricRAGSystem("eval_user", "column", keyword)
        ctx = rag.search_metric_definitions(q["query"], "column", keyword)
        ctx_text = "\n".join(str(x) for x in ctx)
        detail["ok"] = all(c in ctx_text for c in q["expected_columns"])
        detail["hit_detail"] = [c for c in q["expected_columns"] if c not in ctx_text]
    elif q["intent"] == "document":
        rag = MetricRAGSystem("eval_user", "document", keyword)
        chunks = rag.search_vector_documents(q["query"], top_k=3) or []
        ctx_text = "\n".join(str(x.get("content", "")) for x in chunks)
        detail["ok"] = any(k in ctx_text for k in q["expected_keywords"])
    elif q["intent"] == "data":
        try:
            sql = extract_sql(generate_sql(q["query"], ""))
        except Exception as exc:  # noqa: BLE001
            sql = ""
            detail["error"] = f"generate_sql: {exc}"
        detail["sql"] = sql
        valid = bool(sql) and is_safe_select(sql)
        detail["first_try_valid"] = valid
        detail["valid_sql"] = valid
        gen_rows = None
        if valid:
            try:
                _, gen_rows = run_sql(enforce_limit(sql))
                detail["gen_rows"] = len(gen_rows)
            except Exception as exc:  # noqa: BLE001
                # 与在线链路 text_to_sql.query_business_data 一致：执行报错回灌模型修正一次
                detail["first_error"] = str(exc)[:200]
                try:
                    fixed_sql = extract_sql(fix_sql(q["query"], sql, str(exc), ""))
                except Exception as exc2:  # noqa: BLE001
                    fixed_sql = ""
                    detail["error"] = f"fix_sql: {exc2}"
                detail["fixed_sql"] = fixed_sql
                if fixed_sql and is_safe_select(fixed_sql):
                    try:
                        _, gen_rows = run_sql(enforce_limit(fixed_sql))
                        sql = fixed_sql
                        detail["sql"] = sql
                        detail["self_fixed"] = True
                        detail["gen_rows"] = len(gen_rows)
                    except Exception as exc2:  # noqa: BLE001
                        detail["valid_sql"] = False
                        detail["error"] = f"run_sql after fix: {exc2}"
                else:
                    detail["valid_sql"] = False
                    if not detail.get("error"):
                        detail["error"] = "fixed SQL 未通过只读安全校验"
        else:
            detail["valid_sql"] = False
        if detail.get("valid_sql"):
            _, golden_rows = run_sql(q["golden_sql"])
            width = len(golden_rows[0]) if golden_rows and hasattr(golden_rows[0], "__len__") else None
            gen_norm = norm_rows(gen_rows, width=width)
            gold_norm = norm_rows(golden_rows)
            detail["ok"] = rows_equal(gold_norm, gen_norm)
            detail["golden_rows"] = len(golden_rows)
            if not detail["ok"]:
                detail["gen_preview"] = gen_norm[:5]
                detail["gold_preview"] = gold_norm[:5]
        else:
            detail["ok"] = False
    else:  # default
        detail["ok"] = types == "default"

    detail["elapsed"] = round(time.time() - started, 2)
    return detail


def pct(a, b):
    return f"{(a / b * 100):.1f}%" if b else "-"


def main():
    with open(QUESTIONS_FILE, encoding="utf-8") as f:
        questions = [json.loads(line) for line in f if line.strip()]

    results = []
    for q in questions:
        try:
            r = eval_one(q)
        except Exception as exc:  # noqa: BLE001
            r = {
                "id": q["id"],
                "category": q["category"],
                "query": q["query"],
                "expected_intent": q["intent"],
                "ok": False,
                "intent_ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed": None,
            }
        results.append(r)
        print(
            f"[{ 'OK ' if r.get('ok') else 'FAIL'}] {r['id']} {r['category']} "
            f"intent={r.get('pred_intent')} elapse={r.get('elapsed')}s"
            + (f" err={r.get('error')}" if r.get("error") else "")
        )

    by_cat = {}
    for r in results:
        by_cat.setdefault(r["category"], []).append(r)

    def rate(items, key):
        return sum(1 for x in items if x.get(key)) / len(items) if items else 0.0

    intent_acc = rate(results, "intent_ok")
    summary = {
        "total": len(results),
        "intent_accuracy": round(intent_acc, 4),
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "by_category": {},
    }
    for cat, items in by_cat.items():
        summary["by_category"][cat] = {
            "n": len(items),
            "intent_accuracy": round(rate(items, "intent_ok"), 4),
            "task_success": round(rate(items, "ok"), 4),
            "avg_elapsed_s": round(
                sum(x.get("elapsed") or 0 for x in items) / len(items), 2
            ),
        }
    data_items = by_cat.get("数据查询", [])
    if data_items:
        summary["first_try_valid_sql_rate"] = round(rate(data_items, "first_try_valid"), 4)
        summary["self_fixed_count"] = sum(1 for x in data_items if x.get("self_fixed"))
        summary["valid_sql_rate"] = round(rate(data_items, "valid_sql"), 4)
        summary["execution_accuracy"] = round(rate(data_items, "ok"), 4)

    with open(REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, ensure_ascii=False, indent=2, default=str)

    # Markdown 报告
    lines = []
    lines.append("# AI 助手评测基线报告\n")
    lines.append(f"- 生成时间：{summary['generated_at']}")
    lines.append(f"- 评测集：`eval/questions.jsonl`，共 {len(results)} 题")
    lines.append(f"- 整体意图准确率：**{pct(sum(1 for r in results if r.get('intent_ok')), len(results))}**")
    if data_items:
        lines.append(
            f"- Text-to-SQL：首次生成 Valid SQL 率 **{pct(sum(1 for r in data_items if r.get('first_try_valid')), len(data_items))}**，"
            f"（含报错自修正一次）Valid SQL 率 **{pct(sum(1 for r in data_items if r.get('valid_sql')), len(data_items))}**，"
            f"Execution Accuracy **{pct(sum(1 for r in data_items if r.get('ok')), len(data_items))}**，"
            f"自修正成功 {sum(1 for r in data_items if r.get('self_fixed'))} 题"
        )
    lines.append("")
    lines.append("## 分类结果\n")
    lines.append("| 类别 | 题数 | 意图准确率 | 任务成功率 | 平均耗时(s) |")
    lines.append("|---|---|---|---|---|")
    for cat in ["找表", "找字段", "指标口径", "数据查询", "其他"]:
        if cat not in summary["by_category"]:
            continue
        s = summary["by_category"][cat]
        lines.append(
            f"| {cat} | {s['n']} | {pct(s['intent_accuracy'] * s['n'], s['n'])} | "
            f"{pct(s['task_success'] * s['n'], s['n'])} | {s['avg_elapsed_s']} |"
        )
    lines.append("")
    lines.append("## 逐题结果\n")
    lines.append("| ID | 类别 | 问题 | 期望意图 | 预测意图 | 意图 | 任务 | 耗时(s) | 备注 |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for r in results:
        note = ""
        if r.get("error"):
            note = str(r["error"])[:80].replace("|", "/")
        elif r["category"] == "数据查询" and not r.get("ok"):
            note = f"valid={r.get('valid_sql')} genRows={r.get('gen_rows')} goldRows={r.get('golden_rows')}"
        elif not r.get("ok"):
            note = f"keyword={r.get('keyword')}"
        lines.append(
            f"| {r['id']} | {r['category']} | {r['query'].replace('|', '/')} | {r['expected_intent']} | "
            f"{r.get('pred_intent')} | {'OK' if r.get('intent_ok') else 'FAIL'} | "
            f"{'OK' if r.get('ok') else 'FAIL'} | {r.get('elapsed')} | {note} |"
        )

    failed_sql = [r for r in results if r["category"] == "数据查询" and not r.get("ok")]
    if failed_sql:
        lines.append("")
        lines.append("## 数据查询失败明细\n")
        for r in failed_sql:
            lines.append(f"### {r['id']} {r['query']}\n")
            lines.append(f"- 生成 SQL：`{r.get('sql', '')}`")
            if r.get("gen_preview") is not None:
                lines.append(f"- 生成结果（前5行）：`{r.get('gen_preview')}`")
                lines.append(f"- Golden 结果（前5行）：`{r.get('gold_preview')}`")
            if r.get("error"):
                lines.append(f"- 错误：{r['error']}")
            lines.append("")

    lines.append("")
    lines.append("## 评测口径说明\n")
    lines.append("- 意图准确率：与在线链路相同的 qwen-flash 意图识别 prompt 与解析函数（不带对话历史）。")
    lines.append("- 找表 / 找字段：按识别出的关键词构造检索上下文，检查期望表名/字段名是否出现。")
    lines.append("- 指标口径：问题向量化后在 Doris 做 ANN 检索取 top-3，检查是否命中期望的指标标题。")
    lines.append("- 数据查询：与在线链路相同的 Text-to-SQL 生成、只读校验、执行报错回灌模型修正一次后再执行；结果集与 golden SQL 结果比较（顺序无关、数值容差 0.011、生成结果多出的尾列截断后再比）。")
    lines.append("- 时延为每题调用耗时（不含 golden SQL 执行），受网络与模型波动影响，仅供参考。")

    with open(REPORT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("\n===== 汇总 =====")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"报告已写入: {REPORT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
