#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Flask Web 应用入口（对应项目文档 app.py）

页面与接口：
  /register /login /logout              注册 / 登录 / 退出
  /chat + /api/chat + /api/rate         聊天（意图识别 + RAG）/ 评价（点赞 + 星级）
  /admin                                管理员后台
  /api/upload /api/files                上传文档（触发离线向量化）/ 文件列表
  /api/download/<filename>              下载文档
  /api/delete/<filename>                删除文档（同时清理 Doris 中对应向量）

启动方式（在项目根目录的终端里）：
    python app.py            # 默认 http://127.0.0.1:5000
    python app.py --port 5001
"""
import io
import os
import sys
import time
import uuid
from functools import wraps

import mysql.connector
from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import safe_join, secure_filename

import config  # noqa: F401  触发 .env 加载
from config import DB_CONFIG_BUSINESS, KNOWLEDGE_DIR
from document_parser import SUPPORTED_EXTENSIONS
from intent_recognition import execute as intent_execute

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "data-assistant-local-dev-secret")

# 内置知识库基线文件：管理员在后台误删会导致指标口径问答失效，所以禁止删除
PROTECTED_FILES = {"index_define.md"}


def get_db_connection():
    """获取 MySQL 业务库连接"""
    return mysql.connector.connect(charset="utf8mb4", **DB_CONFIG_BUSINESS)


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("请先登录")
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return decorated_function


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("chat"))
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        if not username or not password:
            flash("用户名和密码不能为空")
            return render_template("register.html")
        if len(password) < 6:
            flash("密码长度至少为6位")
            return render_template("register.html")
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            existing_user = cursor.fetchone()
            if existing_user:
                flash("用户名已存在，请选择其他用户名")
                return render_template("register.html")
            password_hash = generate_password_hash(password)
            cursor.execute(
                "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                (username, password_hash),
            )
            conn.commit()
            flash("注册成功，请登录")
            return redirect(url_for("login"))
        except Exception as e:
            flash(f"注册失败: {str(e)}")
            return render_template("register.html")
        finally:
            if "cursor" in locals():
                cursor.close()
            if "conn" in locals():
                conn.close()
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            user = cursor.fetchone()
            if not user:
                flash("用户不存在，请先注册")
                return redirect(url_for("login"))
            if check_password_hash(user["password_hash"], password):
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                cursor.execute(
                    "UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = %s",
                    (user["id"],),
                )
                conn.commit()
                flash("登录成功")
                return redirect(url_for("chat"))
            flash("密码错误")
        except Exception as e:
            flash(f"登录失败: {str(e)}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("您已登出")
    return redirect(url_for("login"))


@app.route("/chat")
@login_required
def chat():
    # 获取用户对话历史数量，用于判断是否是首次访问
    is_first_visit = True
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT COUNT(*) as count FROM user_conversations WHERE user_id = %s",
            (session["user_id"],),
        )
        result = cursor.fetchone()
        is_first_visit = result["count"] == 0 if result else True
    except Exception as e:
        print(f"获取用户对话历史失败: {str(e)}")
    finally:
        if "cursor" in locals():
            cursor.close()
        if "conn" in locals():
            conn.close()
    user_initials = session["username"][0].upper() if session["username"] else "U"
    return render_template(
        "chat.html",
        username=session["username"],
        is_first_visit=is_first_visit,
        user_initials=user_initials,
    )


@app.route("/api/chat", methods=["POST", "GET"])
@login_required
def api_chat():
    if request.method == "GET":
        user_query = request.args.get("query", "")
    else:
        if request.content_type == "application/json":
            json_data = request.get_json() or {}
            user_query = json_data.get("query", "")
        else:
            user_query = request.form.get("query", "")
    user_id = session["user_id"]

    # 空查询 = 欢迎消息请求
    if not user_query.strip():
        welcome_message = """欢迎使用仓语 · 数据智能运营助手

你可以直接向我提问表、字段、指标口径或具体数据，例如：

- 最近 7 天每天的 GMV 是多少？
- 支付 GMV 怎么算？
- dwd_trade_pay_detail_suc_inc 是做什么的？
- 损耗率怎么算？

我会基于 62 张数仓表的元数据、指标知识库与真实数据，为你提供准确解答。"""
        return jsonify({"conversation_id": None, "content": welcome_message, "is_welcome": True})

    # 调用意图识别和对话系统
    try:
        response = intent_execute(user_query, user_id)
        if not response or response.startswith("抱歉"):
            raise ValueError("意图识别模块返回无效响应")
    except Exception as e:
        print(f"API处理错误: {str(e)}")
        response = f"系统错误: {str(e)}\n\n技术细节已记录，请联系管理员"
        return jsonify({"error": True, "content": response, "detail": str(e)}), 500

    # 保存对话历史
    conversation_id = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO user_conversations (user_id, query, response) VALUES (%s, %s, %s)",
            (session["user_id"], user_query, response),
        )
        conversation_id = cursor.lastrowid
        conn.commit()
    except Exception as e:
        print(f"保存对话历史失败: {str(e)}")
    finally:
        if "cursor" in locals():
            cursor.close()
        if "conn" in locals():
            conn.close()

    return jsonify({"conversation_id": conversation_id, "content": response, "is_welcome": False})


@app.route("/api/history")
@login_required
def api_history():
    """获取当前用户的历史对话（按时间正序返回最近 limit 条，可用 before_id 向前翻页）"""
    conn = None
    cursor = None
    try:
        limit = request.args.get("limit", default=30, type=int) or 30
        limit = max(1, min(limit, 100))
        before_id = request.args.get("before_id", type=int)
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        sql = (
            "SELECT id, query, response, created_at, user_rating, user_liked "
            "FROM user_conversations WHERE user_id = %s"
        )
        params = [session["user_id"]]
        if before_id:
            sql += " AND id < %s"
            params.append(before_id)
        sql += " ORDER BY id DESC LIMIT %s"
        params.append(limit + 1)
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        has_more = len(rows) > limit
        rows = rows[:limit]
        rows.reverse()
        conversations = [
            {
                "id": row["id"],
                "query": row["query"],
                "response": row["response"],
                "created_at": row["created_at"].strftime("%Y-%m-%d %H:%M:%S") if row["created_at"] else "",
                "rating": row["user_rating"],
                "liked": bool(row["user_liked"]),
            }
            for row in rows
        ]
        return jsonify({"conversations": conversations, "has_more": has_more})
    except Exception as e:
        print(f"获取对话历史失败: {str(e)}")
        return jsonify({"error": "获取对话历史失败"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@app.route("/api/rate", methods=["POST"])
@login_required
def api_rate():
    """用户评价对话质量（点赞 / 星级），仅允许评价自己的对话"""
    conn = None
    cursor = None
    try:
        data = request.get_json() or {}
        conversation_id = data.get("conversation_id")
        rating = data.get("rating")
        liked = data.get("liked")
        if not conversation_id:
            return jsonify({"error": "缺少对话ID"}), 400
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT id FROM user_conversations WHERE id = %s AND user_id = %s",
            (conversation_id, session["user_id"]),
        )
        if not cursor.fetchone():
            return jsonify({"error": "对话不存在或无权评价"}), 404
        cursor.close()
        cursor = conn.cursor()
        update_fields = ["rated_at = CURRENT_TIMESTAMP"]
        params = []
        if rating is not None:
            update_fields.append("user_rating = %s")
            params.append(rating)
        if liked is not None:
            update_fields.append("user_liked = %s")
            params.append(1 if liked else 0)
        params.extend([conversation_id, session["user_id"]])
        cursor.execute(
            f"UPDATE user_conversations SET {', '.join(update_fields)} WHERE id = %s AND user_id = %s",
            params,
        )
        conn.commit()
        return jsonify({"success": True, "message": "评价成功"})
    except Exception as e:
        print(f"评价保存失败: {str(e)}")
        return jsonify({"error": "评价失败"}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@app.route("/admin")
@login_required
def admin():
    """后台管理页面（仅 admin 用户可进）"""
    if session["username"] != "admin":
        flash("仅管理员可访问后台")
        return redirect(url_for("chat"))
    return render_template("admin.html")


@app.route("/api/upload", methods=["POST"])
@login_required
def upload_file():
    """文件上传 API：保存到知识库目录 -> 记录日志 -> 触发离线向量化"""
    try:
        if session["username"] != "admin":
            return jsonify({"error": "仅管理员可上传文件"}), 403
        if "file" not in request.files:
            return jsonify({"error": "未选择文件"}), 400
        file = request.files["file"]
        if file.filename == "":
            return jsonify({"error": "未选择文件"}), 400

        allowed_extensions = {ext.lstrip(".") for ext in SUPPORTED_EXTENSIONS}
        file_extension = file.filename.rsplit(".", 1)[1].lower() if "." in file.filename else ""
        if file_extension not in allowed_extensions:
            return jsonify({"error": f"不支持的文件类型，仅支持: {', '.join(sorted(allowed_extensions))}"}), 400

        original_name = file.filename
        safe_name = secure_filename(file.filename) or "file"
        # 中文文件名会被 secure_filename 去掉，这里把扩展名补回来（离线向量化只读取 .md 文件）
        if file_extension and not safe_name.lower().endswith("." + file_extension):
            safe_name = f"{safe_name}.{file_extension}"
        unique_filename = f"{uuid.uuid4().hex}_{safe_name}"

        # 保存文件
        os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
        upload_path = os.path.join(KNOWLEDGE_DIR, unique_filename)
        file.save(upload_path)

        # 记录上传日志
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO file_uploads (filename, original_name, uploaded_by, file_size) VALUES (%s, %s, %s, %s)",
                (unique_filename, original_name, session["username"], os.path.getsize(upload_path)),
            )
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"记录上传日志失败: {e}")

        # 调用离线向量化处理（多格式解析 -> 切分 -> embedding -> 余弦去重 -> 写 Doris）
        vectorized = False
        vector_stats = None
        vector_error = None
        mysql_connector = None
        try:
            from vector_build import MysqlConnector

            mysql_connector = MysqlConnector()
            stats = mysql_connector.data_opt_add(unique_filename)
            vectorized = stats.get("chunks", 0) > 0
            vector_stats = stats
            print(f"文件 {original_name} 向量化处理完成: {stats}")
        except Exception as e:
            vector_error = str(e)
            print(f"文件 {original_name} 解析/向量化失败: {vector_error}")
        finally:
            if mysql_connector is not None:
                try:
                    mysql_connector.close()
                except Exception:
                    pass

        return jsonify(
            {
                "success": True,
                "message": "文件上传成功" if vectorized else "文件已保存，但解析/向量化失败",
                "filename": unique_filename,
                "original_name": original_name,
                "vectorized": vectorized,
                "vector_stats": vector_stats,
                "vector_error": vector_error,
            }
        )
    except Exception as e:
        print(f"文件上传失败: {str(e)}")
        return jsonify({"error": f"文件上传失败: {str(e)}"}), 500


@app.route("/api/files")
@login_required
def list_files():
    """获取已上传文件列表（知识库目录下的文件）"""
    try:
        if session["username"] != "admin":
            return jsonify({"error": "仅管理员可查看文件列表"}), 403
        files = []
        if os.path.exists(KNOWLEDGE_DIR):
            for filename in os.listdir(KNOWLEDGE_DIR):
                file_path = os.path.join(KNOWLEDGE_DIR, filename)
                if os.path.isfile(file_path):
                    files.append(
                        {
                            "name": filename,
                            "size": os.path.getsize(file_path),
                            "upload_time": os.path.getctime(file_path),
                        }
                    )
        files.sort(key=lambda x: x["upload_time"], reverse=True)
        return jsonify({"files": files})
    except Exception as e:
        return jsonify({"error": f"获取文件列表失败: {str(e)}"}), 500


@app.route("/api/download/<filename>")
@login_required
def download_file(filename):
    """文件下载 API"""
    try:
        if session["username"] != "admin":
            return jsonify({"error": "仅管理员可下载文件"}), 403
        if ".." in filename or filename.startswith("/") or "\\" in filename:
            return jsonify({"error": "无效的文件名"}), 400
        file_path = safe_join(KNOWLEDGE_DIR, filename)
        if not file_path or not os.path.exists(file_path):
            return jsonify({"error": "文件不存在"}), 404
        original_name = "_".join(filename.split("_")[1:]) if "_" in filename else filename
        # 读入内存再返回：避免 Windows 下文件句柄未释放导致随后删除失败（WinError 32）
        with open(file_path, "rb") as f:
            data = f.read()
        return send_file(
            io.BytesIO(data),
            as_attachment=True,
            download_name=original_name,
            mimetype="application/octet-stream",
        )
    except Exception as e:
        return jsonify({"error": f"文件下载失败: {str(e)}"}), 500


@app.route("/api/delete/<filename>", methods=["DELETE"])
@login_required
def delete_file(filename):
    """文件删除 API：删文件 -> 清 Doris 向量 -> 删上传记录"""
    try:
        if session["username"] != "admin":
            return jsonify({"error": "仅管理员可删除文件"}), 403
        if ".." in filename or filename.startswith("/") or "\\" in filename:
            return jsonify({"error": "无效的文件名"}), 400
        if filename in PROTECTED_FILES:
            return jsonify({"error": "index_define.md 是内置知识库基线文件，不能删除"}), 400
        file_path = safe_join(KNOWLEDGE_DIR, filename)
        if not file_path or not os.path.exists(file_path):
            return jsonify({"error": "文件不存在"}), 404

        # Windows 下若文件刚被下载/占用，句柄释放可能有延迟，重试几次再删除
        for attempt in range(5):
            try:
                os.remove(file_path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.3)

        # 删除向量数据库中该文档的数据
        try:
            from vector_build import MysqlConnector

            mysql_connector = MysqlConnector()
            deleted_count = mysql_connector.data_opt_delete(filename)
            mysql_connector.close()
            print(f"已从向量数据库删除 {deleted_count} 条与文件 '{filename}' 相关的记录")
        except Exception as e:
            print(f"向量数据库删除失败: {str(e)}")

        # 删除上传记录
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("DELETE FROM file_uploads WHERE filename = %s", (filename,))
            conn.commit()
            cursor.close()
            conn.close()
        except Exception as e:
            print(f"删除上传记录失败: {e}")

        return jsonify({"success": True, "message": "文件删除成功，已清理相关向量数据"})
    except Exception as e:
        return jsonify({"error": f"文件删除失败: {str(e)}"}), 500


if __name__ == "__main__":
    port = 5000
    if len(sys.argv) > 2 and sys.argv[1] == "--port":
        port = int(sys.argv[2])
    print(f"启动 Flask 服务: http://127.0.0.1:{port}  (Ctrl+C 停止)")
    app.run(host="0.0.0.0", port=port)
