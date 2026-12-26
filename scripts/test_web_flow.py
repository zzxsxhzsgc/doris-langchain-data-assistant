#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网页端到端验证（需要先在另一个终端运行 python app.py 把服务起起来）

验证：未登录跳转 -> 注册/登录 -> 聊天接口(LLM) -> 评价 -> 权限拦截 -> 管理员后台
      -> 文件列表 -> 上传文档(触发向量化) -> 下载 -> 删除(清向量) -> 内置知识库保护

用法（在项目根目录的终端里）：
    python scripts/test_web_flow.py
"""
import os
import sys
import time

import mysql.connector
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from config import DORIS_CONFIG  # noqa: E402

BASE = os.getenv("WEB_BASE", "http://127.0.0.1:5000")
ADMIN_USER, ADMIN_PWD = "admin", "admin123456"
USER_NAME, USER_PWD = "demo_user", "demo123456"

UPLOAD_MD = """# 课程选课指标口径（upload_demo）

## 选课人数

- 指标名称：选课人数
- 业务含义：统计周期内选择某门课程的去重学生人数，用于衡量课程热度。
- 统计对象：学生，按 student_id 去重。
- 数据来源：hive_prod.dwd.dwd_course_select_di（课程选课明细表）。
- 计算逻辑（SQL 示例）：

```sql
SELECT COUNT(DISTINCT student_id) AS select_student_cnt
FROM dwd.dwd_course_select_di
WHERE select_date = CURRENT_DATE();
```

- 注意事项：退课记录需要排除。
"""


def doris_vec_count(doc_name):
    conn = mysql.connector.connect(charset="utf8mb4", **DORIS_CONFIG)
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM doris_vector_table WHERE document_name = %s", (doc_name,))
    n = cur.fetchone()[0]
    conn.close()
    return n


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    # 等待服务就绪
    for _ in range(40):
        try:
            if requests.get(BASE + "/login", timeout=3).status_code == 200:
                break
        except Exception:
            time.sleep(1)
    else:
        print("[ERROR] Flask 服务未启动，请先在另一个终端运行: python app.py")
        return 1

    # 1) 未登录访问首页 -> 跳转登录页
    r = requests.get(BASE + "/", allow_redirects=False)
    check(
        "未登录访问 / 跳转到 /login",
        r.status_code == 302 and "/login" in r.headers.get("Location", ""),
        f"{r.status_code} {r.headers.get('Location')}",
    )

    # 2) 注册（用户已存在也没关系，后面直接登录）
    for name, pwd in [(ADMIN_USER, ADMIN_PWD), (USER_NAME, USER_PWD)]:
        requests.post(BASE + "/register", data={"username": name, "password": pwd}, allow_redirects=True)

    # 3) 普通用户登录 + 聊天页
    s = requests.Session()
    r = s.post(BASE + "/login", data={"username": USER_NAME, "password": USER_PWD}, allow_redirects=True)
    check("普通用户登录成功并进入聊天页", r.status_code == 200 and "数据智能运营小助手" in r.text, r.url)
    r = s.get(BASE + "/chat")
    check("GET /chat 返回聊天页面", r.status_code == 200 and "数据智能运营小助手" in r.text)

    # 4) 聊天接口（完整 意图识别 -> RAG -> LLM 链路）
    r = s.post(BASE + "/api/chat", json={"query": "支付GMV的指标口径是什么？"}, timeout=120)
    data = r.json() if r.status_code == 200 else {}
    content = data.get("content", "")
    conv_id = data.get("conversation_id")
    print("    聊天回答节选:", content[:80].replace("\n", " "))
    check(
        "POST /api/chat 返回回答（含『GMV』且已保存对话）",
        r.status_code == 200 and "GMV" in content and conv_id is not None,
        f"HTTP {r.status_code}",
    )

    # 5) 评价接口
    r = s.post(BASE + "/api/rate", json={"conversation_id": conv_id, "rating": 5, "liked": True})
    check("POST /api/rate 评价成功", r.status_code == 200 and r.json().get("success") is True, r.text[:80])

    # 6) 普通用户不能进后台
    r = s.get(BASE + "/admin", allow_redirects=False)
    check("普通用户访问 /admin 被拦截（302）", r.status_code == 302, r.status_code)

    # 7) 管理员登录 + 后台页
    sa = requests.Session()
    r = sa.post(BASE + "/login", data={"username": ADMIN_USER, "password": ADMIN_PWD}, allow_redirects=True)
    check("管理员登录成功", r.status_code == 200 and "数据智能运营小助手" in r.text, r.url)
    r = sa.get(BASE + "/admin")
    check("GET /admin 返回后台页面", r.status_code == 200 and "后台文件管理" in r.text)

    # 8) 文件列表
    r = sa.get(BASE + "/api/files")
    files = [f["name"] for f in r.json().get("files", [])] if r.status_code == 200 else []
    check("GET /api/files 列表含 index_define.md", "index_define.md" in files, files[:3])

    # 9) 上传 md 文档（触发离线向量化）
    r = sa.post(
        BASE + "/api/upload",
        files={"file": ("course_metrics.md", UPLOAD_MD.encode("utf-8"), "text/markdown")},
        timeout=180,
    )
    up = r.json() if r.status_code == 200 else {}
    print("    上传响应:", {k: up.get(k) for k in ("success", "filename", "original_name", "error")})
    new_file = up.get("filename", "")
    check(
        "POST /api/upload 上传成功",
        r.status_code == 200 and up.get("success") is True and bool(new_file),
        f"HTTP {r.status_code}",
    )

    if new_file:
        n = doris_vec_count(new_file)
        check("上传后 Doris 中已写入该文档的向量", n > 0, f"{n} 条")

        r = sa.get(BASE + "/api/download/" + new_file)
        check("GET /api/download 能下载刚上传的文件", r.status_code == 200 and "选课人数" in r.text)

        r = sa.delete(BASE + "/api/delete/" + new_file)
        check("DELETE /api/delete 删除成功", r.status_code == 200 and r.json().get("success") is True, r.text[:80])

        n = doris_vec_count(new_file)
        check("删除后 Doris 中该文档向量已清空", n == 0, f"剩余 {n} 条")

        r = sa.get(BASE + "/api/files")
        files2 = [f["name"] for f in r.json().get("files", [])] if r.status_code == 200 else []
        check("删除后文件列表不再包含该文件", new_file not in files2)

    # 10) 内置知识库文件保护
    r = sa.delete(BASE + "/api/delete/index_define.md")
    check("内置 index_define.md 受保护不能删除", r.status_code == 400, r.status_code)

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：Web 端到端验证通过（注册登录 / 聊天 / 评价 / 后台 / 上传下载删除）。")
        return 0
    print(f"有 {checks.count(False)} 项未通过，请把上面的输出发给助手。")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"[ERROR] {type(e).__name__}: {e}")
        sys.exit(1)
