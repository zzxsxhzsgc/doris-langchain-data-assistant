# 基于 Doris + LangChain 构建数据智能运营 AI 助手

一个面向数据团队的自助式智能问答助手：业务方用自然语言提问，系统自动识别意图，
分别走「表信息查询」「字段信息查询」「指标口径查询」「数据查询（Text-to-SQL，融合 SQLBot 思路）」四条链路，
基于生鲜前置仓数仓元数据（sqlglot 解析 62 张表 DDL 与 ETL SQL 生成）、向量知识库与 9 张 ADS 报表真实数据，
由大模型生成 Markdown 回答，解决数仓「找数难、问数繁、答数重」的问题。

> 技术栈：Apache Doris 4.0.3（ANN 向量索引）+ MySQL 8.0 + Python 3.13 + Flask + LangChain + sqlglot + 阿里云百炼（qwen-flash / text-embedding-v3）+ Prompt 工程 + Docker Compose

---

## 1. 项目背景与目标

- 数仓中表数以千计、字段与指标数以万计，业务方找表、问字段、问指标口径全靠数据开发人工答疑，
  数据团队约 20% 的时间花在重复性答疑上。
- 目标：做一个「智能数据运营助手」——
  - **表信息查询**：某张表是做什么的？在哪个分层？有哪些核心字段？
  - **字段信息查询**：某个字段是什么含义、什么类型？
  - **指标口径查询**：某个指标怎么定义、怎么算（给 SQL 示例）？
  - **数据查询**（融合 SQLBot 智能问数）：最近 7 天有多少用户登录？今天支付成功总金额是多少？（Text-to-SQL 生成 SQL → 只读校验 → 示例数仓执行 → 结果表格）
- 自建 25 题回归评测集（`eval/questions.jsonl`，覆盖找表/找字段/指标口径/数据查询/其他），当前基线：意图准确率 25/25、找表命中 6/6、找字段命中 4/4、指标口径 Hit@3 4/4、Text-to-SQL 执行准确率 10/10（详见「13. 评测基线」与 `eval/report.md`）。该评测集以直问句为主，只作回归基线，不代表开放场景的准确率。

## 2. 总体架构（离线 + 在线两条流程）

```
                        ┌────────────────────────────── 离线流程（管理员在后台触发） ──────────────────────────────┐
 管理员上传多种格式文档 ──▶ /api/upload ──▶ data/knowledge/ 保存文件 ──▶ document_parser 解析文本 ──▶ build_vector() 切分(500/50)
                       ──▶ text-embedding-v3 生成 512 维向量 ──▶ 与 Doris 已有向量比余弦相似度（>0.9 判重跳过）
                       ──▶ 不重复的写入 doris_vector_table（HNSW ANN 索引，L2 距离）
 删除文档 ──▶ /api/delete/<filename> ──▶ 删文件 + 按 document_name 删除 Doris 中该文档全部向量
                        └──────────────────────────────────────────────────────────────────────────────────────┘

                        ┌────────────────────────────── 在线流程（用户在网页聊天） ─────────────────────────────┐
 用户输入 Query ──▶ qwen-flash 意图识别 prompt ──▶ 输出「意图类型:关键词」
     ├─ 表信息查询   ──▶ MySQL ods_meta_table_info_dd 按表名/描述 LIKE 匹配 + ods_meta_table_lineage_dd 查上下游血缘
     ├─ 列信息查询   ──▶ MySQL data_metadata.ods_meta_columns_info_dd 按字段名/描述 LIKE 模糊匹配
     ├─ 指标定义查询 ──▶ 查询向量化 ──▶ Doris ANN 近似检索 top3 ──▶ 组装上下文 + 知识库 + 对话历史 ──▶ qwen-flash ──▶ Markdown 回答
     ├─ 数据查询     ──▶ qwen-flash Text-to-SQL（9 张 ADS 表 DDL + 口径示例 SQL + 对话历史）──▶ 只读校验 ──▶ MySQL fresh_ads（31 天，14,871 行）执行 ──▶ 结果表 + qwen-flash ──▶ Markdown 回答
     └─ 其他        ──▶ 返回固定引导话术（提示明确说表名/字段名/指标名）
 回答保存到 MySQL user_conversations，可点赞/打星评价
                        └──────────────────────────────────────────────────────────────────────────────────────┘
```

数据库分工：

| 组件 | 容器 | 宿主机端口 | 账号 | 存什么 |
|---|---|---|---|---|
| Apache Doris 4.0.3（FE+BE） | `doris-quickstart-fe-1` / `-be-1` | 8030(FE Web)、9030(SQL)、8040/9050(BE) | root / 空密码 | 向量库 `doris_document_db.doris_vector_table` |
| MySQL 8.0 | `mysql-quickstart-mysql-1` | 3307 | root / 123456 | `business_db`（用户/对话/上传记录）+ `data_metadata`（表/字段/血缘元数据）+ `dwd`/`dws`（数据查询示例数仓） |

> 说明：本机 3306 被系统自带的 MySQL80 服务占用，所以项目 MySQL 用容器跑在 3307，互不干扰。
> 项目文档里 DB_CONFIG_* 写的是 localhost:3306 / root / 123456，本项目等价改为 127.0.0.1:3307。

## 3. 数据模型

### 3.1 Doris：`doris_vector_table`（`sql/01_create_doris_vector_table.sql`）

```sql
CREATE TABLE `doris_vector_table` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `document_name` text NULL,      -- 文档标识：内置知识库为 index_define.md，上传文档为 <uuid>_<文件名>
  `content` text NULL,            -- 切分后的文本块（chunk）
  `embedding` array<float> NOT NULL,  -- 512 维向量
  INDEX idx_embedding (`embedding`) USING ANN PROPERTIES(
    "dim" = "512", "index_type" = "hnsw", "metric_type" = "l2_distance"
  )
) ENGINE=OLAP
DUPLICATE KEY(`id`)
DISTRIBUTED BY HASH(`id`) BUCKETS 1
PROPERTIES ("replication_allocation" = "tag.location.default: 1");
```

- 近似最近邻（ANN）索引：HNSW 算法、L2 距离、512 维（Doris 4.x 才支持通用索引语法写 ANN）。
- 检索函数：`l2_distance_approximate(embedding, [query向量])`，ORDER BY distance LIMIT k。

### 3.2 MySQL `business_db`（`sql/02_mysql_schema.sql`）

- `users`：id、username（唯一）、password_hash（Werkzeug 哈希）、email、created_at、last_login
- `user_conversations`：id、user_id（外键）、query、response、created_at、user_rating、user_liked、rated_at
- `file_uploads`：id、filename（磁盘唯一名）、original_name、uploaded_by、file_size、upload_time

### 3.3 MySQL `data_metadata`（生鲜前置仓数仓真实元数据快照，dt=20261226；由 `scripts/sync_metadata_from_sql.py` 生成）

- `ods_meta_table_info_dd`：表信息全量表（27 列，主键 (id, dt)），当前 62 张表（ODS 24 / DIM 7 / DWD 13 / DWS 9 / ADS 9）
- `ods_meta_columns_info_dd`：字段信息全量表（14 列），当前 627 个字段（565 个业务字段 + 62 个分区字段 dt）
- `ods_meta_table_lineage_dd`：表级血缘全量表（16 列；source -> target，lineage_type=1），当前 79 条边（覆盖 35 张下游表）

来源：`data/fresh_warehouse_sql/`（从生鲜前置仓离线数仓复制的 2 份建表 DDL + 5 份 DWD/DIM/DWS/ADS 的 INSERT SQL）。
`sync_metadata_from_sql.py` 用 sqlglot（dialect=hive）解析：DDL 抽表/字段/注释/分区列；`INSERT OVERWRITE ... SELECT ... FROM/JOIN`
抽表级血缘（CTE 名不算物理表）。写库前会把旧数据备份到 `data/metadata_backup_<dt>_<ts>.json`。
（`sql/02_mysql_schema.sql` 里的旧 10 张样例表仍保留，仅作为初始化时的占位；`datasource.py` 查询时固定取 `MAX(dt)` 最新快照。）

### 3.4 MySQL `fresh_ads`（生鲜前置仓数仓 ADS 层 9 张报表 × 31 天，Text-to-SQL 执行库）

`scripts/load_fresh_ads.py` 读取 `data/fresh_ads_raw/*.tsv`（279 个文件，来自生鲜数仓 BI 看板导出的 Hive ADS 明细），
在 MySQL 建 `fresh_ads` 库 9 张表并灌入 **14,871 行**（数据日期 2026-11-19 ~ 2026-12-19）：
`ads_trade_gmv_dt`（2,893）、`ads_fulfill_timeliness_dt`（620）、`ads_inventory_turnover_dt`（3,720）、
`ads_loss_rate_dt`（3,720）、`ads_trade_funnel_dt`（651）、`ads_user_retention`（31）、
`ads_trade_refund_rate`（758）、`ads_item_category_top`（1,858）、`ads_warehouse_performance`（620）。
表结构/注释/索引定义在根目录 `fresh_ads_schema.py`（建表脚本与 Text-to-SQL 的 DDL prompt 共用）。
表之间可按 `warehouse_id` / `category1_id` / `dt` 关联；旧的 `dwd` / `dws` 3 张演示表仍在（`sql/03_mysql_warehouse_data.sql`），
但 Text-to-SQL 已切换到 `fresh_ads`。

## 4. 离线流程（文档向量化）

入口：管理员在 `/admin` 上传文档（`/api/upload`）自动触发；也可用 `python scripts/test_offline_flow.py` 验证。

1. **保存文件**：允许扩展名 md/txt/json/csv/xlsx/docx/pdf/doc；文件保存为 `data/knowledge/<uuid>_<安全文件名>`
   （中文名经 `secure_filename` 会丢字符，代码自动补回扩展名）。
2. **多格式解析**（`document_parser.extract_text`）：按扩展名转成纯文本——
   - `.md` / `.txt`：直接读取，文本自动识别 UTF-8 / UTF-16 / GB18030 / GBK / Big5 等编码；
   - `.json`：解析后按 2 空格缩进美化（非法 JSON 按普通文本处理）；
   - `.csv`：首行作列名，数据行展开为「列名: 值 | 列名: 值」；
   - `.xlsx`：`openpyxl` 逐工作表展开为列名 + 数据行（公式取缓存值）；
   - `.docx`：`python-docx` 按顺序提取段落（标题转 Markdown `#`）与表格（单元格用 `|` 分隔）；
   - `.pdf`：`pypdf` 逐页提取文字层（加密 PDF 尝试空密码，扫描版无文字层会给出明确提示）；
   - `.doc`：仅支持实际为 docx 容器的改名文件，旧版二进制 `.doc` 提示另存为 `.docx`。
3. **切分**（`vector_build.build_vector`）：读取 `document_name` 对应的单个文件（不是整个目录）；
   `.md` 沿用 `["# ", "\n\n", "\n", "。"]` 分隔符保持既有切片不变，其它格式用
   `["\n\n", "\n", "。", "；", "！", "？", "，", " ", ""]`，`chunk_size=500, chunk_overlap=50`。
4. **embedding**：每个 chunk 调用百炼 `text-embedding-v3`，`dimension=512`，得到 512 维向量。
5. **余弦相似度去重**（`MysqlConnector.data_opt_add`）：
   取出 Doris 已有向量（单位化），新 chunk 与「库中已有 + 本批已接受」逐条算余弦相似度，
   `> DEDUP_THRESHOLD(0.9)` 判为重复跳过，否则插入 `doris_vector_table`；返回 `{chunks, inserted, duplicates}`。
   `/api/upload` 响应新增 `vectorized` / `vector_stats` / `vector_error`，解析失败时文件仍保存并提示原因。
6. **删除**（`data_opt_delete`）：按 `document_name` 精确匹配删除该文档全部向量（Doris DELETE 的 WHERE 只支持等值/IN 等谓词，不支持 LIKE）。

说明：`build_vector(document_name)` 只处理 `document_name` 对应的单个文件（已修复旧版读取整个知识库目录、
把其它文档 chunk 错标到当前文档名下、导致上传/删除一个文档影响其它文档向量的缺陷）。
多格式解析需要 `pypdf` / `openpyxl` / `python-docx`（已写入 `requirements.txt`）。

内置知识库：`data/knowledge/index_define.md`，收录生鲜前置仓数仓 6 组指标口径（支付GMV与净GMV、履约时效P90与准时率、
缺货率与售罄率、损耗率、库存周转天数、前置仓综合评分），切分后 16 个 chunk 已写入 Doris。
`index_define.md` 在后台被设为受保护文件，不能删除。

## 5. 在线流程（意图识别 + RAG）

入口：`/api/chat` -> `intent_recognition.execute(query, user_id)`。

1. **意图识别**（`intent_recognition.py`）：用 prompt 让 `qwen-flash` 只输出 `意图类型:关键词`，
   五类：表信息查询 / 列信息查询 / 指标定义查询 / 数据查询 / 其他。`parse_intent` 做了容错解析（中文冒号、星号、空白）。
   prompt 里附带该用户最近 6 条对话历史（过滤固定兜底话术），用于识别「那昨天呢」「今天呢」这类省略式追问；
   映射为 types：table / column / document / data / default。
2. **检索上下文**（`MetricRAGSystem.search_metric_definitions`）：
   - `document`：把用户问题 embedding（512 维）-> `DorisVectorClient` 走 9030 端口执行
     `l2_distance_approximate(embedding, [...]) ORDER BY distance LIMIT 3`，取 top3 chunk 的 content；
   - `table`：`datasource.search_by_table(kw)` -> 在最新元数据快照（`dt = MAX(dt)`）上做 `table_name LIKE %kw% OR comment LIKE %kw%`，
     并调用 `datasource.search_by_table_lineage(kw)` 查一跳上下游血缘（79 条表级边），格式化为「上游表 库.表（层） → 下游表 库.表（层）」一并作为上下文；
     元数据表（data_metadata）未命中时回退到 `search_vector_documents(query)`（Doris 向量检索，可命中管理员上传的文档）；
   - `column`：`datasource.search_by_column(kw)` -> 在最新快照上做 `column_name LIKE %kw% OR column_desc LIKE %kw%`；
     元数据未命中时同样回退到 Doris 向量检索；
   - `data`：融合 SQLBot 智能问数（`text_to_sql.py`）：qwen-flash 按「`fresh_ads` 9 张表的 DDL + 生鲜口径示例 SQL（6 条，日期以 `MAX(dt)` 锚定）+ 最近 5 条对话消息」生成 MySQL `SELECT` ->
     `is_safe_select` 只读安全校验（仅允许单条 SELECT/WITH，拒绝写操作与多语句）-> 在 MySQL `fresh_ads` 库执行（9 张 ADS 表 × 31 天，14,871 行）
     （执行报错会把错误反馈给模型修正一次）-> 得到「SQL + Markdown 结果表」上下文；
   - `default`：固定话术。
3. **组装 Prompt + 对话历史**（`rag.py`）：按类型选模板（表/字段/指标/数据查询/默认各一套），
   表格类 prompt 里内置元数据表 DDL 方便模型理解字段；回答要求固定四级标题结构
   （指标口径：指标确认 / 指标定义 / 计算逻辑 SQL 示例 / 补充说明；
   数据查询：查询说明 / SQL 语句 / 查询结果 / 结果解读，且禁止编造结果之外的数字），
   `RunnableWithMessageHistory` + `FileChatMessageHistory`（`data/chat_history/<user_id>.json`，只带最近 5 条）提供多轮记忆。
4. **调用模型**：LangChain `ChatTongyi(model_name="qwen-flash") | StrOutputParser`，返回 Markdown。
5. **保存对话**：`user_conversations` 插入 (user_id, query, response)，返回 conversation_id，供 `/api/rate` 点赞/打星。

## 6. Web 层（Flask）

`app.py` 路由：

| 路由 | 方法 | 说明 |
|---|---|---|
| `/` | GET | 未登录返回落地页 `landing.html`（产品介绍 + 进入助手/注册入口），已登录跳 `/chat` |
| `/register` `/login` `/logout` | GET/POST | 注册（密码≥6 位，Werkzeug 哈希）、登录（写 session、更新 last_login）、登出 |
| `/chat` | GET | 聊天页；查询对话数判断首次访问（首次触发欢迎消息，有历史则自动加载最近 30 轮对话） |
| `/api/chat` | POST/GET | 空 query 返回欢迎语；否则 意图识别 + RAG，保存对话返回 JSON |
| `/api/history` | GET | 当前用户历史对话（按时间正序，`limit` 默认 30 最大 100，`before_id` 向前翻页，带已有点赞/星级状态） |
| `/api/rate` | POST | 更新自己对话的 user_rating / user_liked / rated_at（非本人对话返回 404） |
| `/admin` | GET | 仅 `username == 'admin'` 可进后台（其余重定向回聊天页） |
| `/api/upload` | POST | 仅管理员；保存文件 + file_uploads 记录 + 多格式解析触发离线向量化；返回 `vectorized` / `vector_stats` / `vector_error` |
| `/api/files` | GET | 仅管理员；列出知识库目录文件（name/size/upload_time） |
| `/api/download/<filename>` | GET | 仅管理员；safe_join 防路径穿越；读入内存返回（避免 Windows 句柄锁） |
| `/api/delete/<filename>` | DELETE | 仅管理员；保护 index_define.md；删文件 + 清 Doris 向量 + 删 file_uploads 记录 |

前端 `templates/`：五页面统一 Terminal Industries 工业风（白 `#FFFFFF` + 浅灰 `#F0F0F0` + 墨绿 `#052424` + 青柠 `#ABFF02`，Inter Tight / Geist Mono 本地字体，无阴影，控件 radius 8px / 卡片 24px；风格清单见 `docs/风格提取清单_Terminal工业风.md`）：
`landing.html`（未登录落地页）+ `_auth_brand.html`（登录/注册共用左侧品牌面板）、`login.html`、`register.html`（深墨绿背景 + 白色表单分栏）、`chat.html`（墨绿头部 + 白色画布 + 浅灰消息气泡 + 青柠发送键；marked 4.3.0 渲染 Markdown + highlight.js 高亮 SQL、打字机效果、点赞/星级评价、欢迎语；登录后自动从 `/api/history` 恢复最近 30 轮历史对话、显示时间与已有点赞/星级状态，顶部「加载更早的对话」可向前翻页）、`admin.html`（墨绿头部 + 浅灰画布 + 白色面板，文件上传/管理）。
静态资源已本地化到 `static/vendor/`（bootstrap 5.3.0、marked 4.3.0、highlight.js 11.7.0），不依赖外网 CDN；样式在 `static/css/`：`landing.css`、`app-theme.css`（内页共享 tokens/按钮/表单/提示条/顶部栏）、`auth.css`、`chat.css`、`admin.css`，交互在 `static/js/landing.js`，字体在 `static/fonts/`。

## 7. 文件清单

```
├── docker-compose-doris.yaml     # Doris 4.0.3 FE+BE 容器（镜像走 docker.1ms.run 源）
├── docker-compose-mysql.yaml     # MySQL 8.0 容器（3307->3306，mysql_native_password）
├── requirements.txt              # 依赖：mysql-connector-python / dashscope / python-dotenv / numpy / langchain-* / flask / sqlglot / pypdf / openpyxl / python-docx
├── .env                          # DASHSCOPE_API_KEY=sk-xxx（阿里云百炼 Key；已 .gitignore）
├── .gitignore                    # 忽略 .env、__pycache__/
├── config.py                     # 全部配置：Doris/MySQL 连接、知识库目录、切分参数、embedding 模型/维度、去重阈值 0.9
├── sql/01_create_doris_vector_table.sql   # Doris 向量表 DDL
├── sql/02_mysql_schema.sql                # business_db + data_metadata 建库建表 + 元数据样例数据
├── sql/03_mysql_warehouse_data.sql        # 旧 dwd/dws 演示表（保留，已不作为 Text-to-SQL 数据源；当前使用 fresh_ads）
├── data/knowledge/index_define.md         # 知识库：生鲜数仓 6 组指标口径（16 个 chunk）
├── data/fresh_warehouse_sql/              # 生鲜数仓 DDL + DWD/DIM/DWS/ADS ETL SQL（sqlglot 解析元数据/血缘的输入）
├── data/fresh_ads_raw/                    # 生鲜数仓 9 张 ADS 表 × 31 天 TSV（279 个文件，14,871 行）
├── eval/questions.jsonl                   # 25 题评测集（找表/找字段/指标口径/数据查询/其他）
├── eval/run_eval.py                       # 评测脚本（意图准确率 / 命中率 / Text-to-SQL 执行准确率）
├── eval/report.md                         # 最近一次评测基线报告
├── data/chat_history/                     # 对话历史 json（运行时生成）
├── document_parser.py            # 多格式文档解析：md/txt/json/csv/xlsx/docx/pdf/doc -> 纯文本
├── vector_build.py               # 离线流程：build_vector(单文档) / MysqlConnector(data_opt_add/delete/select)
├── doris_vector_search.py        # 自研轻量 Doris 向量检索封装（AuthOptions / DorisVectorClient / .search().limit().select().to_list()）
├── datasource.py                 # MySQL 元数据查询（取 MAX(dt) 最新快照）：search_by_table / search_by_column / search_by_table_lineage
├── fresh_ads_schema.py           # 生鲜数仓 ADS 9 张表的 MySQL 表结构定义（建表脚本与 Text-to-SQL DDL 共用）
├── text_to_sql.py                # 数据查询：Text-to-SQL 生成 + 只读安全校验 + MySQL fresh_ads 执行（融合 SQLBot 思路）
├── utils.py                      # Decimal/datetime JSON 序列化
├── rag.py                        # 三套 Prompt 模板 + 对话历史 + MetricRAGSystem.query_metric
├── intent_recognition.py         # 意图识别 Prompt + 解析 + 分派
├── app.py                        # Flask 入口
├── templates/                    # landing / login / register / chat / admin 五页面
├── static/vendor/                # 本地化的 bootstrap/marked/highlight.js
├── static/css/landing.css        # 落地页样式（Terminal 工业风 tokens / 组件 / 响应式 / reduced-motion）
├── static/css/app-theme.css      # 内页共享主题（tokens / 字体 / 按钮 / 表单 / 提示条 / 顶部栏）
├── static/css/auth.css           # 登录 / 注册页样式（墨绿品牌面板 + 白色表单面板）
├── static/css/chat.css           # 聊天页样式（头部 / 气泡 / Markdown / 评价 / 输入区）
├── static/css/admin.css          # 后台管理样式（侧边菜单 / 上传区 / 文件列表）
├── static/js/landing.js          # 落地页交互（导航深浅切换、控制台标签页、数字滚动、滚动揭示）
├── static/fonts/                 # 本地免费字体 Inter Tight + Geist Mono（SIL OFL，latin 子集）
└── scripts/
    ├── init_doris.py             # 建 Doris 向量表 + 校验（8 项）
    ├── test_doris_vector.py      # 3 条测试向量写入 + l2_distance_approximate 检索（5 项）
    ├── init_mysql.py             # 建 MySQL 库表 + 旧样例数据
    ├── sync_metadata_from_sql.py # sqlglot 解析生鲜数仓 DDL/ETL -> data_metadata 三张表（先备份再替换）
    ├── load_fresh_ads.py         # 生鲜数仓 9 张 ADS 表 × 31 天 TSV -> MySQL fresh_ads 库
    ├── test_dashscope.py         # 验证 API Key / qwen-flash / text-embedding-v3（3 项）
    ├── test_offline_flow.py      # 离线流程验证（8 项）
    ├── test_document_parser.py   # 多格式文档解析验证（15 项，不依赖 Doris / LLM）
    ├── test_online_flow.py       # 在线流程验证（15 项，含数据查询/血缘/上下文追问，真模型调用）
    └── test_web_flow.py          # Web 端到端验证（24 项，需先起 python app.py）
```

## 8. 从零启动步骤

```powershell
# 0) 前置：Docker Desktop 运行中；项目根目录终端
# 1) 启动 Doris 和 MySQL 容器
docker compose -f docker-compose-doris.yaml up -d
docker compose -f docker-compose-mysql.yaml up -d
# 2) 安装依赖
python -m pip install -r requirements.txt
# 3) 在项目根目录 .env 写入 DASHSCOPE_API_KEY=sk-你的百炼Key（阿里云百炼控制台 API-KEY 管理页复制，35 位）
# 4) 初始化
python scripts/init_doris.py              # 建 Doris 库表 + 校验
python scripts/init_mysql.py              # 建 MySQL 库表 + 旧样例数据
python scripts/sync_metadata_from_sql.py  # 解析生鲜数仓 SQL -> 62 表 / 627 字段 / 79 条表级血缘（先备份旧元数据）
python scripts/load_fresh_ads.py          # 生鲜数仓 9 张 ADS 表 × 31 天（14,871 行）-> MySQL fresh_ads 库
python scripts/test_offline_flow.py       # 知识库文档向量化写 Doris + 检索验证
python scripts/test_document_parser.py    # 多格式文档解析自测（不依赖 Doris / LLM）
python eval/run_eval.py                   # 可选：跑 25 题评测基线，输出 eval/report.md
# 5) 启动 Web
python app.py                       # http://127.0.0.1:5000
```

预置账号（测试时创建）：管理员 `admin / admin123456`；普通用户 `demo_user / demo123456`（也可在注册页自行注册）。

> ⚠️ **Doris FE 内存坑（必看）**：官方 `doris:fe-4.0.3` 镜像的 `fe.conf` 默认 `JAVA_OPTS_FOR_JDK_17` 是 `-Xmx8192m -Xms8192m`。
> Docker Desktop 默认虚拟机只有 ~7.6GB 内存时，FE 堆会用掉 5GB+（实际存活对象只有几百 MB），
> 宿主机可用内存被吃光，BE 查询报 `MEM_ALLOC_FAILED ... sys available memory xxx MB`，表现为聊天接口 500。
> 修复：调小 FE 堆并重启 FE（数据在容器层，`docker restart` 不会丢数据）：
> ```powershell
> docker exec doris-quickstart-fe-1 sed -i 's/-Xmx8192m -Xms8192m/-Xmx2048m -Xms512m/' /opt/apache-doris/fe/conf/fe.conf
> docker restart doris-quickstart-fe-1
> ```
> 注意：`docker compose down/up` 重建容器会丢失该修改（也会丢容器内数据），重建后需重新执行上面的 sed 并重新初始化/上传文档。

## 9. 验证脚本与预期结论

| 脚本 | 检查内容 | 结果 |
|---|---|---|
| `scripts/init_doris.py` | FE/BE 存活、版本 4.0.x、表存在、ANN 索引 dim=512/hnsw/l2_distance | 8/8 |
| `scripts/test_doris_vector.py` | A=[1,0..] C=归一化[0.99,0.1..] B=[0,1..]，查询 A 距离 0 / 0.100626 / 1.414214 | 5/5 |
| `scripts/init_mysql.py` | 4 库 9 表、元数据表非空 + 旧示例数仓 24/27/15 行、中文正常 | 通过 |
| `scripts/test_dashscope.py` | Key 格式 & 长度 35、qwen-flash 可用、embedding 512 维 | 3/3 |
| `scripts/sync_metadata_from_sql.py --dry-run` | sqlglot 解析 62 张表 DDL、36 条 INSERT；输出 627 字段、79 条唯一边；0 条解析失败 | 通过 |
| `scripts/test_offline_flow.py` | index_define.md 16 chunk 判重（第 2 次 0 插入）；「支付GMV指标口径」「履约P90和准时率」检索命中；按文档删除 | 8/8 |
| `scripts/test_online_flow.py` | 意图解析单测；新元数据表/字段/血缘模糊匹配；Text-to-SQL 解析与只读安全校验；fresh_ads 近7天 GMV=124360.76；5 条端到端链路（表/字段/指标/数据查询/其他）+ 表血缘问答 + 上下文追问（那昨天呢）+ 对话历史落盘 | 15/15 |
| `eval/run_eval.py` | 25 题评测集：意图准确率 100%、找表 6/6、找字段 4/4、指标口径 Hit@3 4/4、Text-to-SQL Valid SQL 100% / 执行准确率 10/10 | 基线 |
| `scripts/test_document_parser.py` | md/txt（UTF-8+GBK）/json/csv/xlsx/docx/pdf/doc（docx 改名）解析；旧版 .doc、空文件、无文字层 PDF、不支持格式报错；build_vector 切分 csv/docx（mock embedding） | 15/15 |
| `scripts/test_web_flow.py` | 未登录返回落地页/登录/聊天/评价/历史对话（加载、正序、分页、未登录拦截、越权评价拦截）/权限拦截/管理员后台/上传（.md 与 .txt 多格式解析→向量化）→下载→删除清向量/知识库保护（24 项） | 12-30 全过（24/24，多格式解析改动后复测） |

## 10. 关键设计点

1. **为什么向量检索用 Doris 而不是 Milvus / OpenSearch / Chroma**：
   BI 平台本来就在 Doris 上，直接复用同一套数据和 SQL 能力，避免引入独立向量数据库带来的数据同步与运维成本；
   Doris 4.x 原生支持 ANN 索引（HNSW、L2），OLAP 查询和向量检索放一起做。
2. **去重阈值**：当前 `DEDUP_THRESHOLD = 0.9`（`config.py`），尚未做系统的阈值对比实验；
   后续计划抽样标注相似/不相似 pair，在 0.75~0.9 之间对比去重率与误杀率后再调整。
3. **分类路由而非全走向量**：表/字段信息是结构化元数据，走 MySQL LIKE 精确便宜；
   指标口径是长文本知识，走 embedding + 向量检索 + RAG。
4. **防幻觉**：把检索内容作为「已知信息」塞进 prompt；要求固定 Markdown 结构、不存在时明确说未收录；
   default 分支只回引导话术不做推断；多轮只带最近 5 条历史。
5. **融合 SQLBot 智能问数（Text-to-SQL）**：意图识别多一类「数据查询」；SQL 生成带表结构 DDL + 口径示例 SQL 校准 + 最近对话历史；
   执行前做只读安全校验（仅单条 SELECT/WITH、关键字黑名单、无 LIMIT 自动补上限）；执行报错回灌模型修正一次；
   回答只引用真实查询结果，禁止编造数字。数据源为生鲜数仓 9 张 ADS 报表（31 天，14,871 行），「最近 N 天」统一以表内 `MAX(dt)` 为锚点（不用 `CURDATE()`）。
6. **元数据与血缘自动解析**：`scripts/sync_metadata_from_sql.py` 用 sqlglot 解析生鲜数仓 DDL 与 ETL SQL，
   生成 62 张表 / 627 个字段元数据与 79 条表级血缘边，替代手写样例；`datasource.py` 固定取最新 `dt` 快照查询。
7. **评测基线**：`eval/run_eval.py` 用 25 题自建回归集分别测意图、找表/字段、指标检索与 Text-to-SQL 执行准确率，
   报告写入 `eval/report.md`；当前题目以直问句为主，只作回归基线。
6. **Prompt 工程要点**：说清楚要什么、固定输出格式、给示例、注入数据上下文、限制乱编、拆步骤、控制风格、模板+动态数据。
7. **工程适配（Windows/国内环境）**：Docker 镜像源 `docker.1ms.run`；MySQL 容器改用 3307；
   `.env` + python-dotenv 管 Key；自写 `doris_vector_search.py` 替代会把 `mysql-connector-python` 覆盖坏的第三方包；
   下载接口读入内存返回修复 Windows 删除文件 WinError 32。

## 11. 已知局限与可优化方向

- **去重是 Python 逐条余弦计算**（O(新chunk × 库中向量数)）：数据量大时慢，可改为 numpy 批量矩阵运算 / 分批 / 借助 Doris ANN 查询候选再判重。
- **多格式解析的边界**：扫描版 PDF 无文字层时需先 OCR；旧版二进制 `.doc` 需另存为 `.docx`；`.xlsx` 读取缓存值（未计算公式）、合并单元格会重复填充；复杂 Word 页眉/页脚/文本框未提取。
- **load_vector 一次性把全表向量读进内存**（仅用于判断是否为空），可精简；`get_history` 文件历史为单机文件，可换 Redis/MySQL。
- **同步调用大模型**：一次问答数秒，无流式输出；可改 SSE 流式、加缓存和并发。
- **血缘是表级、一跳**：由 `INSERT ... SELECT ... FROM/JOIN` 解析得到 79 条边，未做列级血缘与多跳图遍历；元数据/血缘来自 SQL 解析，不含真实 Hive Metastore 同步。
- **检索仍是意图路由 + 单路检索**：表/字段用 MySQL LIKE（未建全文索引），指标用 Doris 向量 top-3；没有多路召回、RRF 融合与精排。
- **Text-to-SQL 只读校验是正则 + 关键字黑名单**（未上 sqlglot AST 校验与表白名单），数据源只有 MySQL `fresh_ads` 9 张表，未做表/行级权限与查询超时。
- **评测集是 25 题小型回归基线**：题目以含表名/字段名的直问句为主，缺少同义改写、跨表描述与复杂多跳题；数据查询题与 prompt 示例口径接近，100% 不代表开放场景准确率。
- **安全**：Flask `secret_key`、session 默认配置、无 CSRF/登录限流；生产需 HTTPS 与更严格的鉴权。

## 12. 成本

- qwen-flash：输入 0.15 元/百万 Token，输出 1.5 元/百万 Token（0-128K 档）；无免费额度。
- text-embedding-v3：约 0.5~0.7 元/百万 Token。
- 单次问答约 0.001~0.003 元；整个项目全部验证脚本跑完约 1 元以内（账户充值 10 元足够）。

## 13. 评测基线（2026-12-26）

评测脚本：`python eval/run_eval.py`（题目见 `eval/questions.jsonl`，完整报告见 `eval/report.md`）。

| 类别 | 题数 | 意图准确率 | 任务成功率 | 平均耗时(s) |
|---|---|---|---|---|
| 找表 | 6 | 100% | 100%（6/6） | 0.44 |
| 找字段 | 4 | 100% | 100%（4/4） | 0.34 |
| 指标口径 | 4 | 100% | 100%（4/4，Hit@3） | 0.66 |
| 数据查询 | 10 | 100% | 100%（Valid SQL 10/10，执行准确率 10/10，其中 1 题执行报错经自修正后通过） | 1.67 |
| 其他 | 1 | 100% | 100% | 0.27 |

> 说明：这是自建小型回归基线，找表/找字段题大多直接包含表名/字段名，数据查询题与示例口径接近，结果偏高；后续补检索评测时应加入同义改写、业务描述找表和复杂多表/窗口函数题。
> 评测过程中出现过 1 个 bad case：模型在 `HAVING rnk <= 5` 中引用窗口函数别名 `rnk`，MySQL 报错 3594；已在 SQL 生成 prompt 里补充「TopN 直接 ORDER BY ... LIMIT N，或写成子查询」规则，并让评测脚本与在线链路一样包含「执行报错回灌模型修正一次」，复测通过。
