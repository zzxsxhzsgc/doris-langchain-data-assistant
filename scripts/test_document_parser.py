#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证多格式文档解析 + 切分（不依赖 Doris / DashScope / 大模型）。

覆盖：.md / .txt(UTF-8+GBK) / .json / .csv / .xlsx / .docx / .pdf / .doc(docx改名)，
以及旧版二进制 .doc、空文本、不支持格式的明确报错；最后 monkeypatch embed_text
验证 vector_build.build_vector 可以把非 md 文档切分并生成向量。

用法（在项目根目录的终端里）：
    python scripts/test_document_parser.py
"""
import io
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from document_parser import DocumentParseError, extract_text  # noqa: E402
import vector_build  # noqa: E402


def make_pdf(path, text):
    """手工生成一个带文字层的最小单页 PDF（Helvetica，ASCII 文本），用于测试 pypdf 提取"""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 18 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n".encode())
    out.write(b"0000000000 65535 f \n")
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    with open(path, "wb") as f:
        f.write(out.getvalue())


def main():
    checks = []

    def check(name, ok, detail=""):
        checks.append(bool(ok))
        print(f"[{'OK' if ok else 'FAIL'}] {name}{(' -> ' + str(detail)) if detail else ''}")

    tmp = tempfile.mkdtemp(prefix="doc_parser_test_")
    try:
        # 1) .md
        p = os.path.join(tmp, "a.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# 指标口径\n\n支付 GMV = SUM(gmv_amount)\n")
        text = extract_text(p)
        check(".md 正常解析", "# 指标口径" in text and "SUM(gmv_amount)" in text)

        # 2) .txt：UTF-8 与 GBK（Windows 记事本常见编码）
        p = os.path.join(tmp, "utf8.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("生鲜损耗率 = 损耗数量 / 总数量")
        check(".txt（UTF-8）正常解析", "损耗率" in extract_text(p))
        p = os.path.join(tmp, "gbk.txt")
        with open(p, "wb") as f:
            f.write("生鲜周转天数口径说明".encode("gbk"))
        check(".txt（GBK）自动识别编码", extract_text(p) == "生鲜周转天数口径说明", extract_text(p)[:30])

        # 3) .json
        p = os.path.join(tmp, "b.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write('{"指标":{"支付GMV":"SUM(gmv_amount)","净GMV":"扣退款"}}')
        text = extract_text(p)
        check(".json 解析并美化", '"支付GMV": "SUM(gmv_amount)"' in text and "\n" in text)

        # 4) .csv
        p = os.path.join(tmp, "c.csv")
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            f.write("指标,公式,负责人\n支付GMV,SUM(gmv_amount),张三\n净GMV,扣退款,李四\n")
        text = extract_text(p)
        check(
            ".csv 按列名展开为逐行文本",
            "列名: 指标 | 公式 | 负责人" in text and "指标: 支付GMV" in text and "公式: SUM(gmv_amount)" in text,
        )

        # 5) .xlsx（多工作表）
        from openpyxl import Workbook

        p = os.path.join(tmp, "d.xlsx")
        wb = Workbook()
        ws = wb.active
        ws.title = "指标"
        ws.append(["指标", "公式"])
        ws.append(["支付GMV", "SUM(gmv_amount)"])
        ws2 = wb.create_sheet("口径")
        ws2.append(["字段", "含义"])
        ws2.append(["gmv_amount", "支付金额"])
        wb.save(p)
        text = extract_text(p)
        check(
            ".xlsx 逐工作表解析",
            "工作表：指标" in text and "指标: 支付GMV" in text and "工作表：口径" in text and "含义: 支付金额" in text,
        )

        # 6) .docx（标题 + 段落 + 表格）
        from docx import Document

        p = os.path.join(tmp, "e.docx")
        doc = Document()
        doc.add_heading("损耗率口径", level=2)
        doc.add_paragraph("损耗率 = 损耗数量 / 总数量")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "字段"
        table.cell(0, 1).text = "说明"
        table.cell(1, 0).text = "loss_rate"
        table.cell(1, 1).text = "损耗率"
        doc.save(p)
        text = extract_text(p)
        check(
            ".docx 提取标题/段落/表格",
            "## 损耗率口径" in text and "损耗数量 / 总数量" in text and "loss_rate | 损耗率" in text,
        )

        # 7) .pdf（手工生成带文字层的最小 PDF）
        p = os.path.join(tmp, "f.pdf")
        make_pdf(p, "Payment GMV definition: SUM(gmv_amount)")
        text = extract_text(p)
        check(".pdf 逐页提取文本", "Payment GMV definition" in text and "第 1 页" in text, text[:50])

        # 8) .doc：实际为 docx 容器的改名文件可以解析；旧版二进制 .doc 给出明确提示
        p = os.path.join(tmp, "fake_docx.doc")
        shutil.copy(os.path.join(tmp, "e.docx"), p)
        check(".doc（实为 docx 容器）可解析", "损耗率口径" in extract_text(p))
        p = os.path.join(tmp, "legacy.doc")
        with open(p, "wb") as f:
            f.write(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
        try:
            extract_text(p)
            legacy_msg = ""
        except DocumentParseError as e:
            legacy_msg = str(e)
        check("旧版二进制 .doc 报错并提示另存为 .docx", "另存为 .docx" in legacy_msg, legacy_msg[:40])

        # 9) 异常输入
        p = os.path.join(tmp, "empty.txt")
        with open(p, "w", encoding="utf-8") as f:
            f.write("   \n\n  ")
        try:
            extract_text(p)
            empty_msg = ""
        except DocumentParseError as e:
            empty_msg = str(e)
        check("空文本文件报错", "内容为空" in empty_msg, empty_msg[:30])

        p = os.path.join(tmp, "no_text.pdf")
        make_pdf(p, "")
        try:
            extract_text(p)
            nopdf_msg = ""
        except DocumentParseError as e:
            nopdf_msg = str(e)
        check("无文字层 PDF 给出明确提示", "未提取到文字" in nopdf_msg, nopdf_msg[:30])

        p = os.path.join(tmp, "bad.exe")
        with open(p, "wb") as f:
            f.write(b"abc")
        try:
            extract_text(p)
            unsupported_msg = ""
        except DocumentParseError as e:
            unsupported_msg = str(e)
        check("不支持格式报错", "不支持的文件格式" in unsupported_msg, unsupported_msg[:30])

        # 10) build_vector：非 md 文档也能切分并生成向量（mock embed_text，不调用真实 API / Doris）
        old_knowledge_dir = vector_build.KNOWLEDGE_DIR
        old_embed = vector_build.embed_text
        try:
            vector_build.KNOWLEDGE_DIR = tmp
            vector_build.embed_text = lambda chunk: [0.0] * 8
            shutil.copy(os.path.join(tmp, "c.csv"), os.path.join(tmp, "upload_demo.csv"))
            data = vector_build.build_vector("upload_demo.csv")
            check(
                "build_vector 支持 .csv 上传文档",
                len(data) >= 1 and all(doc == "upload_demo.csv" for doc, _, _ in data) and "支付GMV" in data[0][1],
                f"{len(data)} 个 chunk",
            )
            shutil.copy(os.path.join(tmp, "e.docx"), os.path.join(tmp, "upload_demo.docx"))
            data2 = vector_build.build_vector("upload_demo.docx")
            check(
                "build_vector 支持 .docx 上传文档",
                len(data2) >= 1 and "损耗率口径" in data2[0][1],
                f"{len(data2)} 个 chunk",
            )
        finally:
            vector_build.KNOWLEDGE_DIR = old_knowledge_dir
            vector_build.embed_text = old_embed
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("-" * 50)
    if all(checks):
        print(f"全部通过（{len(checks)}/{len(checks)}）：多格式文档解析与切分正常。")
        return 0
    print(f"有 {checks.count(False)} 项未通过，请把上面的输出发给助手。")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"[ERROR] {type(e).__name__}: {e}")
        sys.exit(1)
