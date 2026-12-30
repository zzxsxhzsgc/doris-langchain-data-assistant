#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识库上传文档解析：把各种格式统一转成纯文本，供 vector_build 切分 + embedding。

支持格式：
  .md / .txt         直接读取文本（自动识别 UTF-8 / UTF-16 / GB18030 / GBK 等编码）
  .json              解析后按 2 空格缩进美化（非法 JSON 按普通文本处理）
  .csv               第一行作列名，数据行展开为「列名: 值 | 列名: 值」
  .xlsx              逐个工作表读取，展开为列名 + 数据行
  .docx              按顺序提取段落（标题转 Markdown #）与表格（单元格用 | 分隔）
  .pdf               逐页提取文本（pypdf；扫描版无文字层会给出明确报错）
  .doc               仅支持实际为 docx 容器的 .doc；旧版二进制 .doc 提示另存为 .docx

第三方解析库（pypdf / openpyxl / python-docx）在对应函数内延迟导入，
未安装时抛出 DocumentParseError，不影响其它格式的解析。
"""
import csv
import io
import json
import os
import zipfile

SUPPORTED_EXTENSIONS = {".md", ".txt", ".json", ".csv", ".xlsx", ".docx", ".pdf", ".doc"}
TEXT_ENCODINGS = ("utf-8-sig", "gb18030", "gbk", "big5", "latin-1")


class DocumentParseError(ValueError):
    """文档解析失败（错误信息可直接展示给管理员）"""


def _read_text(path):
    """按常见编码依次尝试解码文本文件（覆盖 Windows 记事本 UTF-8/GBK/UTF-16）"""
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    for encoding in TEXT_ENCODINGS:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _normalize(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip()


def _parse_plain(path):
    return _read_text(path)


def _parse_json(path):
    text = _read_text(path)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # 非法 JSON 不直接失败，仍按普通文本入库，方便人工排查
        return text
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _rows_to_lines(rows, title_prefix=""):
    """把二维表（首行表头）展开为逐行「列名: 值 | 列名: 值」文本"""
    if not rows:
        return []
    header = rows[0]
    lines = []
    if title_prefix:
        lines.append(title_prefix)
    header_cells = [c for c in header if c]
    if header_cells:
        lines.append("列名: " + " | ".join(header_cells))
    for i, row in enumerate(rows[1:], start=1):
        pairs = []
        for j, value in enumerate(row):
            if value == "":
                continue
            name = header[j] if j < len(header) and header[j] else f"列{j + 1}"
            pairs.append(f"{name}: {value}")
        if pairs:
            lines.append(f"第 {i} 行 | " + " | ".join(pairs))
    return lines


def _parse_csv(path):
    text = _read_text(path)
    reader = csv.reader(io.StringIO(text))
    rows = []
    for row in reader:
        cells = [str(cell).strip() for cell in row]
        if any(cells):
            rows.append(cells)
    lines = _rows_to_lines(rows, f"# CSV 数据：{os.path.basename(path)}")
    return "\n".join(lines)


def _parse_xlsx(path):
    try:
        from openpyxl import load_workbook
    except ImportError as e:
        raise DocumentParseError("解析 .xlsx 需要安装 openpyxl（pip install openpyxl）") from e
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as e:
        raise DocumentParseError(f"读取 .xlsx 失败: {e}") from e
    sections = []
    try:
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = ["" if value is None else str(value).strip() for value in row]
                if any(cells):
                    rows.append(cells)
            lines = _rows_to_lines(rows, f"## 工作表：{ws.title}")
            if len(lines) > 1:
                sections.append("\n".join(lines))
    except DocumentParseError:
        raise
    except Exception as e:
        raise DocumentParseError(f"读取 .xlsx 失败: {e}") from e
    finally:
        wb.close()
    return "\n\n".join(sections)


def _parse_docx(path):
    try:
        from docx import Document
        from docx.oxml.ns import qn
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as e:
        raise DocumentParseError("解析 .docx 需要安装 python-docx（pip install python-docx）") from e
    try:
        doc = Document(path)
    except Exception as e:
        raise DocumentParseError(f"读取 .docx 失败: {e}") from e

    blocks = []
    for child in doc.element.body.iterchildren():
        if child.tag == qn("w:p"):
            paragraph = Paragraph(child, doc)
            text = paragraph.text.strip()
            if not text:
                continue
            style_name = ""
            try:
                style_name = (paragraph.style.name or "").lower()
            except Exception:
                pass
            if style_name.startswith("heading") or style_name.startswith("标题"):
                digits = "".join(ch for ch in style_name if ch.isdigit())
                level = max(1, min(int(digits) if digits else 1, 6))
                blocks.append(f"{'#' * level} {text}")
            else:
                blocks.append(text)
        elif child.tag == qn("w:tbl"):
            table = Table(child, doc)
            for row in table.rows:
                cells = []
                for cell in row.cells:
                    value = " ".join(cell.text.split())
                    # 合并单元格在 python-docx 里会重复同一内容，去掉相邻重复
                    if not cells or cells[-1] != value:
                        cells.append(value)
                if any(cells):
                    blocks.append(" | ".join(cells))
    return "\n\n".join(blocks)


def _parse_pdf(path):
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise DocumentParseError("解析 .pdf 需要安装 pypdf（pip install pypdf）") from e
    try:
        reader = PdfReader(path)
        if getattr(reader, "is_encrypted", False):
            try:
                decrypted = reader.decrypt("")
            except Exception:
                decrypted = 0
            if not decrypted:
                raise DocumentParseError("PDF 已加密，无法读取，请先解除密码保护后再上传")
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                page_text = page.extract_text() or ""
            except Exception as e:
                print(f"读取 PDF 第 {index} 页文本失败: {e}")
                page_text = ""
            page_text = _normalize(page_text)
            if page_text:
                pages.append(f"# 第 {index} 页\n\n{page_text}")
    except DocumentParseError:
        raise
    except Exception as e:
        raise DocumentParseError(f"读取 .pdf 失败: {e}") from e
    if not pages:
        raise DocumentParseError("PDF 中未提取到文字（可能是扫描版图片，需要先 OCR 转成文本再上传）")
    return "\n\n".join(pages)


def _parse_doc(path):
    # 有些 .doc 实际是 .docx 改了扩展名（zip 容器），按 docx 解析
    if zipfile.is_zipfile(path):
        return _parse_docx(path)
    raise DocumentParseError("旧版二进制 .doc 暂不支持直接解析，请用 Word / WPS 另存为 .docx 后再上传")


_PARSERS = {
    ".md": _parse_plain,
    ".txt": _parse_plain,
    ".json": _parse_json,
    ".csv": _parse_csv,
    ".xlsx": _parse_xlsx,
    ".docx": _parse_docx,
    ".pdf": _parse_pdf,
    ".doc": _parse_doc,
}


def extract_text(file_path):
    """解析单个知识库文档为纯文本；不支持 / 空内容 / 解析失败抛 DocumentParseError"""
    ext = os.path.splitext(file_path)[1].lower()
    if ext not in _PARSERS:
        raise DocumentParseError(
            f"不支持的文件格式: {ext or '无扩展名'}（支持 {', '.join(sorted(SUPPORTED_EXTENSIONS))}）"
        )
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"知识库文件不存在: {file_path}")
    text = _normalize(_PARSERS[ext](file_path))
    if not text:
        raise DocumentParseError("文件内容为空，无法解析出文本")
    return text
