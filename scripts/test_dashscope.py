#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证阿里云百炼 API Key：各调用一次 qwen-flash（对话）和 text-embedding-v3（向量）。

前置条件：项目根目录的 .env 文件里已填写 DASHSCOPE_API_KEY=sk-xxx。

用法（在项目根目录的终端里）：
    python scripts/test_dashscope.py
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config  # noqa: E402,F401  这个 import 会自动加载项目根目录的 .env 文件


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(ok)
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    key = (os.getenv("DASHSCOPE_API_KEY") or "").strip()
    if not key:
        print("[FAIL] 没读到 API Key。")
        print("       请打开项目根目录的 .env 文件，在 DASHSCOPE_API_KEY= 后面粘贴你的 Key，Ctrl+S 保存后再运行本脚本。")
        return 1
    print(f"读到 API Key: {key[:6]}...{key[-4:]}（长度 {len(key)}）")
    if not re.fullmatch(r"sk-[A-Za-z0-9]{32}", key):
        print("[WARN] Key 格式看起来不对：正常应该是 sk- 开头、共 35 个字符（sk- + 32 位字母数字）。")
        print("       如果后面调用失败，请到百炼控制台 API-KEY 管理页点「复制」按钮重新复制，替换 .env 里的内容。")

    try:
        from dashscope import Generation, TextEmbedding
    except ImportError:
        print("[FAIL] 还没装 dashscope。先在终端运行: python -m pip install -r requirements.txt")
        return 1

    # 1) 对话模型 qwen-flash
    try:
        resp = Generation.call(
            model="qwen-flash",
            api_key=key,
            messages=[{"role": "user", "content": "用一句话回答：什么是数据仓库？"}],
        )
        if getattr(resp, "status_code", None) == 200:
            out = resp.output
            text = getattr(out, "text", None)
            if not text:
                text = out["choices"][0]["message"]["content"]
            check("qwen-flash 对话模型调用成功", True, text[:60].replace("\n", " "))
        else:
            check(
                "qwen-flash 对话模型调用成功", False,
                f"{getattr(resp, 'status_code', '')} {getattr(resp, 'code', '')} {getattr(resp, 'message', '')}",
            )
    except Exception as e:
        check("qwen-flash 对话模型调用成功", False, f"{type(e).__name__}: {e}")

    # 2) 向量模型 text-embedding-v3（512 维，与 Doris 向量表维度一致）
    try:
        emb = TextEmbedding.call(
            model="text-embedding-v3",
            api_key=key,
            input="用户每日登录事实表",
            dimension=512,
        )
        if getattr(emb, "status_code", None) == 200:
            vec = emb.output["embeddings"][0]["embedding"]
            check("text-embedding-v3 向量模型调用成功", True, f"向量维度={len(vec)}")
            check("向量维度为 512（与 Doris 表一致）", len(vec) == 512, len(vec))
        else:
            check(
                "text-embedding-v3 向量模型调用成功", False,
                f"{getattr(emb, 'status_code', '')} {getattr(emb, 'code', '')} {getattr(emb, 'message', '')}",
            )
    except Exception as e:
        check("text-embedding-v3 向量模型调用成功", False, f"{type(e).__name__}: {e}")

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：API Key 可用，两个模型都能正常调用。")
        return 0
    print(f"有 {checks.count(False)} 项未通过。常见原因：Key 填错/多了空格、百炼服务没开通、额度用完或欠费。把上面的输出发给助手。")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"[ERROR] {type(e).__name__}: {e}")
        print("请把这段报错发给助手。")
        sys.exit(1)
