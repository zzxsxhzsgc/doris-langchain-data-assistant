# 基于 Doris + LangChain 构建数据智能运营 AI 助手

一个面向数据团队的自助式智能问答助手：业务方用自然语言提问，系统自动识别意图，
分别走「表信息查询」「字段信息查询」「指标口径查询」「数据查询（Text-to-SQL，融合 SQLBot 思路）」四条链路，
基于元数据、向量知识库与示例数仓，由大模型生成 Markdown 回答，解决数仓「找数难、问数繁、答数重」的问题。

> 技术栈：Apache Doris 4.0.3（ANN 向量索引）+ MySQL 8.0 + Python 3.13 + Flask + LangChain + 阿里云百炼（qwen-flash / text-embedding-v3）+ Prompt 工程 + Docker Compose

---

## 1. 项目背景与目标

- 数仓中表数以千计、字段与指标数以万计，业务方找表、问字段、问指标口径全靠数据开发人工答疑，
  数据团队约 20% 的时间花在重复性答疑上。
- 目标：做一个「智能数据运营助手」——
  - **表信息查询**：某张表是做什么的？在哪个分层？有哪些核心字段？
  - **字段信息查询**：某个字段是什么含义、什么类型？
  - **指标口径查询**：某个指标怎么定义、怎么算（给 SQL 示例）？
  - **数据查询**（融合 SQLBot 智能问数）：最近 7 天有多少用户登录？今天支付成功总金额是多少？（Text-to-SQL 生成 SQL → 只读校验 → 示例数仓执行 → 结果表格）
- 效果指标（项目文档口径）：问答准确率 85%+，单名数据开发平均每月节省约 10 小时答疑时间。

## 2. 总体架构（离线 + 在线两条流程）

```
                        ┌────────────────────────────── 离线流程（管理员在后台触发） ──────────────────────────────┐
 管理员上传 .md 文档 ──▶ /api/upload ──▶ data/knowledge/ 保存文件 ──▶ build_vector() 切分(500/50)
                       ──▶ text-embedding-v3 生成 512 维向量 ──▶ 与 Doris 已有向量比余弦相似度（>0.9 判重跳过）
                       ──▶ 不重复的写入 doris_vector_table（HNSW ANN 索引，L2 距离）
 删除文档 ──▶ /api/delete/<filename> ──▶ 删文件 + 按 document_name 删除 Doris 中该文档全部向量
                        └──────────────────────────────────────────────────────────────────────────────────────┘

                        ┌────────────────────────────── 在线流程（用户在网页聊天） ─────────────────────────────┐
 用户输入 Query ──▶ qwen-flash 意图识别 prompt ──▶ 输出「意图类型:关键词」
     ├─ 表信息查询   ──▶ MySQL ods_meta_table_info_dd 按表名/描述 LIKE 匹配 + ods_meta_table_lineage_dd 查上下游血缘
     ├─ 列信息查询   ──▶ MySQL data_metadata.ods_meta_columns_info_dd 按字段名/描述 LIKE 模糊匹配
     ├─ 指标定义查询 ──▶ 查询向量化 ──▶ Doris ANN 近似检索 top3 ──▶ 组装上下文 + 知识库 + 对话历史 ──▶ qwen-flash ──▶ Markdown 回答
     ├─ 数据查询     ──▶ qwen-flash Text-to-SQL（DDL + 口径示例 SQL + 对话历史）──▶ 只读校验 ──▶ MySQL 示例数仓(dwd/dws)执行 ──▶ 结果表 + qwen-flash ──▶ Markdown 回答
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

### 3.3 MySQL `data_metadata`（模拟 Hive -> MySQL 元数据同步链路的结果，各 10 行样例数据）

- `ods_meta_table_info_dd`：表信息全量表（表名/库名/分层 ODS-DWD-DWS-ADS/描述/存储大小/访问次数/是否冷表等 27 列，主键 (id, dt)）
- `ods_meta_columns_info_dd`：字段信息全量表（表名/字段名/类型/描述/是否分区字段等 14 列）
- `ods_meta_table_lineage_dd`：表血缘全量表（上游表 -> 下游表，lineage_type 1=下游/-1=上游，16 列）

样例表包括 `dwd_user_login_di`（用户每日登录事实表）、`dws_user_behavior_1d`（用户日行为宽表）、
`ads_user_summary_dm`、`dwd_payment_fact_di`、`ods_log_raw_dd` 等 10 张。

### 3.4 MySQL 示例数仓 `dwd` / `dws`（`sql/03_mysql_warehouse_data.sql`）

「数据查询」意图的 Text-to-SQL 执行库（融合 SQLBot 智能问数思路）：
`dwd.dwd_user_login_di`（24 行）、`dws.dws_user_behavior_1d`（27 行）、`dwd.dwd_payment_fact_di`（15 行）。
日期基于 `CURDATE()` 动态生成（初始化时刷新），保证「今天 / 近7天 / 近30天」等口径随时可查；
数据与 `index_define.md` 的指标口径一致（如近 7 天去重登录用户 = 6、今天 DAU = 2、今天支付成功金额 = 398.50）。

## 4. 离线流程（文档向量化）

入口：管理员在 `/admin` 上传文档（`/api/upload`）自动触发；也可用 `python scripts/test_offline_flow.py` 验证。

1. **保存文件**：允许扩展名 txt/md/pdf/doc/docx/json/csv/xlsx；文件保存为 `data/knowledge/<uuid>_<安全文件名>`
   （中文名经 `secure_filename` 会丢字符，代码自动补回扩展名；离线向量化只读取 `.md` 文件）。
2. **切分**（`vector_build.build_vector`）：读取知识库目录下所有 `.md`，
   `RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50, separators=["# ", "\n\n", "\n", "。"])`。
3. **embedding**：每个 chunk 调用百炼 `text-embedding-v3`，`dimension=512`，得到 512 维向量。
4. **余弦相似度去重**（`MysqlConnector.data_opt_add`）：
   取出 Doris 已有向量（nu 单位化），新 chunk 与「库中已有 + 本批已接受」逐条算余弦相似度，
   `> DEDUP_THRESHOLD(0.9)` 判为重复跳过，否则插入 `doris_vector_table`；返回 `{chunks, inserted, duplicates}`。
5. **删除**（`data_opt_delete`）：按 `document_name` 精确匹配删除该文档全部向量（Doris DELETE 的 WHERE 只支持等值/IN 等谓词，不支持 LIKE）。

内置知识库：`data/knowledge/index_define.md`，收录 6 个指标口径（近7天用户总数、最近30天活跃用户总数、
日活跃用户数 DAU、人均行为次数、支付订单数、支付金额 GMV），切分后 6 个 chunk 已写入 Doris。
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
   - `table`：`datasource.search_by_table(kw)` -> `WHERE table_name LIKE %kw% OR comment LIKE %kw%`，
     并调用 `datasource.search_by_table_lineage(kw)` 查上下游血缘，格式化为「上游表 库.表（层） → 下游表 库.表（层）」一并作为上下文；
     元数据表（data_metadata）未命中时回退到 `search_vector_documents(query)`（Doris 向量检索，可命中管理员上传的建表语句文档）；
   - `column`：`datasource.search_by_column(kw)` -> `WHERE column_name LIKE %kw% OR column_desc LIKE %kw%`；
     元数据未命中时同样回退到 Doris 向量检索；
   - `data`：融合 SQLBot 智能问数（`text_to_sql.py`）：qwen-flash 按「表结构 DDL + 口径示例 SQL 校准 + 最近 5 条对话历史」生成 MySQL `SELECT` ->
     `is_safe_select` 只读安全校验（仅允许单条 SELECT/WITH，拒绝写操作与多语句）-> 在 MySQL 示例数仓（dwd/dws）执行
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
| `/` | GET | 未登录跳 `/login`，已登录跳 `/chat` |
| `/register` `/login` `/logout` | GET/POST | 注册（密码≥6 位，Werkzeug 哈希）、登录（写 session、更新 last_login）、登出 |
| `/chat` | GET | 聊天页；查询对话数判断首次访问（is_first_visit 触发欢迎消息） |
| `/api/chat` | POST/GET | 空 query 返回欢迎语；否则 意图识别 + RAG，保存对话返回 JSON |
| `/api/rate` | POST | 更新 user_rating / user_liked / rated_at |
| `/admin` | GET | 仅 `username == 'admin'` 可进后台（其余重定向回聊天页） |
| `/api/upload` | POST | 仅管理员；保存文件 + file_uploads 记录 + 触发离线向量化 |
| `/api/files` | GET | 仅管理员；列出知识库目录文件（name/size/upload_time） |
| `/api/download/<filename>` | GET | 仅管理员；safe_join 防路径穿越；读入内存返回（避免 Windows 句柄锁） |
| `/api/delete/<filename>` | DELETE | 仅管理员；保护 index_define.md；删文件 + 清 Doris 向量 + 删 file_uploads 记录 |

前端 `templates/`：`login.html`、`register.html`、`chat.html`、`admin.html`（Bootstrap 页面；
`chat.html` 用 marked 4.3.0 渲染 Markdown + highlight.js 高亮 SQL、打字机效果、点赞/星级评价、欢迎语）。
静态资源已本地化到 `static/vendor/`（bootstrap 5.3.0、marked 4.3.0、highlight.js 11.7.0），不依赖外网 CDN。

## 7. 文件清单

```
├── docker-compose-doris.yaml     # Doris 4.0.3 FE+BE 容器（镜像走 docker.1ms.run 源）
├── docker-compose-mysql.yaml     # MySQL 8.0 容器（3307->3306，mysql_native_password）
├── requirements.txt              # 依赖：mysql-connector-python / dashscope / python-dotenv / numpy / langchain-* / flask
├── .env                          # DASHSCOPE_API_KEY=sk-xxx（阿里云百炼 Key；已 .gitignore）
├── .gitignore                    # 忽略 .env、__pycache__/
├── config.py                     # 全部配置：Doris/MySQL 连接、知识库目录、切分参数、embedding 模型/维度、去重阈值 0.9
├── sql/01_create_doris_vector_table.sql   # Doris 向量表 DDL
├── sql/02_mysql_schema.sql                # business_db + data_metadata 建库建表 + 元数据样例数据
├── sql/03_mysql_warehouse_data.sql        # dwd/dws 示例数仓（数据查询 Text-to-SQL 的执行库，日期基于 CURDATE() 动态生成）
├── data/knowledge/index_define.md         # 知识库：6 个指标口径
├── data/chat_history/                     # 对话历史 json（运行时生成）
├── vector_build.py               # 离线流程：build_vector / MysqlConnector(data_opt_add/delete/select)
├── doris_vector_search.py        # 自研轻量 Doris 向量检索封装（AuthOptions / DorisVectorClient / .search().limit().select().to_list()）
├── datasource.py                 # MySQL 元数据查询：search_by_table / search_by_column / search_by_table_lineage
├── text_to_sql.py                # 数据查询：Text-to-SQL 生成 + 只读安全校验 + MySQL 示例数仓执行（融合 SQLBot 思路）
├── utils.py                      # Decimal/datetime JSON 序列化
├── rag.py                        # 三套 Prompt 模板 + 对话历史 + MetricRAGSystem.query_metric
├── intent_recognition.py         # 意图识别 Prompt + 解析 + 分派
├── app.py                        # Flask 入口
├── templates/                    # login / register / chat / admin 四页面
├── static/vendor/                # 本地化的 bootstrap/marked/highlight.js
└── scripts/
    ├── init_doris.py             # 建 Doris 向量表 + 校验（8 项）
    ├── test_doris_vector.py      # 3 条测试向量写入 + l2_distance_approximate 检索（5 项）
    ├── init_mysql.py             # 建 MySQL 四库 9 表（含示例数仓）+ 校验（19 项）
    ├── test_dashscope.py         # 验证 API Key / qwen-flash / text-embedding-v3（3 项）
    ├── test_offline_flow.py      # 离线流程验证（8 项）
    ├── test_online_flow.py       # 在线流程验证（15 项，含数据查询/血缘/上下文追问，真模型调用）
    └── test_web_flow.py          # Web 端到端验证（16 项，需先起 python app.py）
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
python scripts/init_doris.py        # 建 Doris 库表 + 校验
python scripts/init_mysql.py        # 建 MySQL 四库九表 + 元数据/示例数仓样例
python scripts/test_offline_flow.py # 知识库文档向量化写 Doris + 检索验证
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
| `scripts/init_mysql.py` | 4 库 9 表、3 张元数据表各 10 行 + 示例数仓 24/27/15 行、中文正常 | 19/19 |
| `scripts/test_dashscope.py` | Key 格式 & 长度 35、qwen-flash 可用、embedding 512 维 | 3/3 |
| `scripts/test_offline_flow.py` | 第 1 次 6 chunk 入库；第 2 次 6 条全部判重 0 插入；两个语义问题检索命中；按文档删除 | 8/8 |
| `scripts/test_online_flow.py` | 意图解析单测；表/字段/血缘模糊匹配单测；Text-to-SQL 解析与只读安全校验单测；示例数仓近7天登录用户=6；5 条端到端链路（表/字段/指标/数据查询/其他）+ 表血缘问答 + 上下文追问（那昨天呢）+ 对话历史落盘 | 15/15 |
| `scripts/test_web_flow.py` | 未登录跳转/登录/聊天/评价/权限拦截/管理员后台/上传→向量化→下载→删除清向量/知识库保护 | 16/16 |

## 10. 关键设计点

1. **为什么向量检索用 Doris 而不是 Milvus / OpenSearch / Chroma**：
   BI 平台本来就在 Doris 上，直接复用同一套数据和 SQL 能力，避免引入独立向量数据库带来的数据同步与运维成本；
   Doris 4.x 原生支持 ANN 索引（HNSW、L2），OLAP 查询和向量检索放一起做。
2. **去重阈值怎么定**（最大挑战）：阈值太高（0.9）知识冗余、太低（0.7）误杀业务口径；
   做法是抽样真实数据人工标注、在 0.75/0.8/0.85 下对比误杀率与去重率取平衡（约 0.8）。
   代码里 `DEDUP_THRESHOLD` 目前是 0.9（沿用文档源码），后续可补一次阈值对比实验校准。
3. **分类路由而非全走向量**：表/字段信息是结构化元数据，走 MySQL LIKE 精确便宜；
   指标口径是长文本知识，走 embedding + 向量检索 + RAG。
4. **防幻觉**：把检索内容作为「已知信息」塞进 prompt；要求固定 Markdown 结构、不存在时明确说未收录；
   default 分支只回引导话术不做推断；多轮只带最近 5 条历史。
5. **融合 SQLBot 智能问数（Text-to-SQL）**：意图识别多一类「数据查询」；SQL 生成带表结构 DDL + 口径示例 SQL 校准 + 最近对话历史；
   执行前做只读安全校验（仅单条 SELECT/WITH、关键字黑名单、无 LIMIT 自动补上限）；执行报错回灌模型修正一次；
   回答只引用真实查询结果，禁止编造数字。
6. **Prompt 工程要点**：说清楚要什么、固定输出格式、给示例、注入数据上下文、限制乱编、拆步骤、控制风格、模板+动态数据。
7. **工程适配（Windows/国内环境）**：Docker 镜像源 `docker.1ms.run`；MySQL 容器改用 3307；
   `.env` + python-dotenv 管 Key；自写 `doris_vector_search.py` 替代会把 `mysql-connector-python` 覆盖坏的第三方包；
   下载接口读入内存返回修复 Windows 删除文件 WinError 32。

## 11. 已知局限与可优化方向

- **去重是 Python 逐条余弦计算**（O(新chunk × 库中向量数)）：数据量大时慢，可改为 numpy 批量矩阵运算 / 分批 / 借助 Doris ANN 查询候选再判重。
- **build_vector 每次读取全部 .md 重新切分 embedding**：可改为只处理本次上传的文件；非 .md 上传（pdf/docx/txt）目前不会真正向量化，需接对应解析器（python-docx / PyPDF 等）。
- **load_vector 一次性把全表向量读进内存**（仅用于判断是否为空），可精简；`get_history` 文件历史为单机文件，可换 Redis/MySQL。
- **同步调用大模型**：一次问答数秒，无流式输出；可改 SSE 流式、加缓存和并发。
- **数据时效**：元数据表有 dt 分区字段，模糊查询未按最新 dt 过滤，真实同步场景需加 `WHERE dt = 最新业务日期`。
- **数据查询只面向 3 张示例数仓表**：未做表/行级权限与查询超时，SQL 校验是正则 + 关键字黑名单（生产可换 sqlglot 做 AST 解析 + 只读数据库账号）。
- **安全**：Flask `secret_key`、session 默认配置、无 CSRF/登录限流；生产需 HTTPS 与更严格的鉴权。
- **评测**：目前为脚本化端到端断言，未做准确率基准集；可补充固定 QA 测试集跑准确率。

## 12. 成本

- qwen-flash：输入 0.15 元/百万 Token，输出 1.5 元/百万 Token（0-128K 档）；无免费额度。
- text-embedding-v3：约 0.5~0.7 元/百万 Token。
- 单次问答约 0.001~0.003 元；整个项目全部验证脚本跑完约 1 元以内（账户充值 10 元足够）。
