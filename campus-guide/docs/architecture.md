# 校园百事通 · 架构说明

## 分层

| 层 | 目录 | 职责 |
|---|---|---|
| 入口层 | `web/` | 主界面：对话 / 办事向导 / 校园速查 / 校园生活 / 管理后台；后台独立侧栏：概览 / 知识库管理 / 通知管理 / 校园内容管理 / 入库任务 / 评测看板 / 日志管理。仅通过 HTTP 访问后端，后台需登录 |
| 编排层 | `agent/` | 路由、生成、会话、办事状态机、工具调用 |
| 检索层 | `retrieval/` | 双路召回、RRF、重排、引用校验 |
| 知识层 | `kb/` | 解析、清洗、切块、元数据、建索引 |
| 模型与工具 | `agent/llm.py`、`agent/tools/` | 模型客户端与外部工具适配 |

横切能力：

- 评测：`eval/`，只调 `POST /api/ask`。
- 运维：`GET /api/health`、`GET /api/stats`。
- 安全：`POST /api/admin/login` 与管理接口的 `X-Admin-Token`。

## 依赖方向

```text
web/app.py
    │ HTTP
    ▼
agent/api/                     ← 接口层（按业务域拆分的 router 包）
    ├── __init__.py            组装 app、访问日志中间件、启动预热
    ├── models.py              全部请求/响应模型（字段唯一来源）
    ├── common.py              运行时状态、知识库加载、入库任务、日志
    ├── security.py            口令校验、令牌签发、require_admin
    ├── ask_flow.py            路由→检索→生成→引用校验的流程编排
    └── routers/               search / ask / sop / tools / kb / notices / campus / auth / logs / eval / ops
    │
    ▼
agent/router.py · agent/generate.py · agent/sop/engine.py · agent/tools/
    │
    ▼
retrieval/service.py
    │
    ▼
retrieval/hybrid.py · retrieval/rerank.py · retrieval/cite.py
    │
    ▼
kb/parse.py · kb/clean.py · kb/chunk.py
```

约束：

- 禁止反向依赖；`kb/` 不得 import `agent/` 或 `retrieval/`。
- `eval/` 只允许通过 HTTP 访问系统，不得 import 业务模块。
- `web/` 只通过 HTTP 访问系统；后端地址统一从 `config.api_base_url()` 读取。

## 接口层分包

`agent/api/` 是接口契约的唯一来源。拆分规则是**一个业务域一个 router 文件**，路由 URL、请求与响应字段均与拆分前完全一致：

| 文件 | 业务域 | 路径 |
|---|---|---|
| `routers/ops.py` | 运维 | `GET /api/health`、`POST /api/feedback`、`GET /api/stats` |
| `routers/search.py` | 检索 | `POST /api/search` |
| `routers/ask.py` | 问答 | `POST /api/ask`（含 SSE 与限流） |
| `routers/sop.py` | 办事向导 | `GET /api/matters`、`POST /api/sop/*` |
| `routers/tools.py` | 工具 | `GET /api/tools/{name}` |
| `routers/kb.py` | 知识库管理 | `/api/upload`、`/api/ingest`、`/api/docs*`、`/api/admin/tasks*` |
| `routers/notices.py` | 通知 | `GET /api/notices`、`/api/admin/notices*` |
| `routers/campus.py` | 校园内容 | `GET /api/campus/{section}`、`PUT /api/admin/campus/{section}` |
| `routers/auth.py` | 管理认证 | `POST /api/admin/login`、`POST /api/admin/logout` |
| `routers/logs.py` | 日志管理 | `/api/admin/logs*` |
| `routers/eval.py` | 评测 | `GET /api/eval/summary` |

新增接口时：先在 `models.py` 定义模型，再到对应 router 注册，最后同步 `docs/api.md`；`tests/test_api_routers.py` 会校验路由是否都已挂到 app 上，并锁定 27 个路径 / 31 个操作的总量。

## 校园内容

校园速查（`quick`）和校园生活（`life`）使用独立的分类和条目，不进入问答检索链路。`kb/campus.py` 首次按栏目从 `kb/campus_samples.json` 初始化 SQLite，默认写入 `data/campus.sqlite3`，可通过 `CAMPUS_DB_PATH` 设置。示例条目以 `is_sample` 标识。

前端公开读取栏目，在分类宫格中搜索并查看详情。管理端以 `X-Admin-Token` 和读取时的 `revision` 提交整栏分类与条目。版本不一致时返回 409，管理员应重新加载后再编辑。

## 问答数据流

```text
data/raw/*.pdf|docx|txt
    │ kb/parse.py
    ▼
data/parsed/*（保留页码）
    │ kb/clean.py
    ▼
清洗后文本
    │ kb/chunk.py
    ▼
data/chunks.jsonl（13 字段元数据）
    │ 建索引
    ▼
Chroma 向量库 + BM25 索引
    │ retrieval/
    ▼
候选知识块（带页码与章节）
    │ agent/
    ▼
结构化回答卡片
```

## 当前实现状态

- 知识层：`parse` / `clean` / `chunk` / `build_all` 已实现；示例文档 3 篇切出 16 块。
- 检索层：向量嵌入默认使用 `LocalHashEmbedder`（字符 bigram 哈希向量），可选本地 bge；向量召回与 BM25 经 RRF 融合，再用 `LocalOverlapReranker` 词面重排。Chroma 持久化，集合为空时 BM25 仍可从知识块文件工作，不能仅凭问答接口可用判定向量索引正常。
- 编排层：规则路由、材料约束生成、无 Key 抽取式兜底、逐句引用校验、拒答阈值；接口按业务域拆到 `agent/api/routers/` 下 11 个模块。
- 管理认证：`.env` 的 `ADMIN_PASSWORD` 明文兼容值或 `ADMIN_PASSWORD_HASH` scrypt 哈希 + 内存 token（默认 8h）+ `X-Admin-Token`；当前受保护接口要求二者至少配置一个。
- 知识库管理：异步上传任务、单文档增量索引、同标题自动版本替代、禁用/切块预览。
- 接口：27 个唯一路径 / 31 个操作，覆盖问答检索、管理认证与知识库管理、校园内容、通知、办事向导、工具、反馈、评测汇总和日志；天气接入 Open-Meteo，校历/电话/空教室因数据源待确认仍返回 501。
- 流式问答：`/api/ask` 在 `stream=true` 时以 SSE 推送 `meta → delta* → citations? → final`；正文输出后仅在有通过校验的引用时发送一次 `citations`。前端以 `final` 中的答案和引用为准，空引用不回填候选材料；模型只输出带 `[n]` 的纯文本，置信度由后端按引用校验计算。
- 通知：`kb/notices.py` 存储，`data/notices.json`；手动发布 + 文档入库/替代/禁用自动生成；侧栏显示最新 3 条，详情与“全部通知”用弹窗。
- 配置：`campus-guide/config.py` 统一加载 `.env` 并读取全部键；后端、知识库管理与前端都从这里取配置，不再直接读 `os.environ`。
- 日志：HTTP 中间件输出结构化访问日志（方法/路径/状态码/耗时/请求 ID，不含问题原文与 IP）；检索不足、模型失败、天气降级写 warn。
- 评测：`data/eval/questions.csv` 提供 30 道示例题；`eval/run_eval.py` 通过 HTTP 执行 7 种模式，产物写入 `eval/results/` 并自动生成 `eval/report.md`（10 列指标表 + 口径与限制章节，全部由脚本产出）。2026-12-11 完整复测 210 条、0 请求错误、仅 1 条降级，完整系统要点达标率 83.3%；`GET /api/eval/summary` 供看板读取。
- 多子问题：只对规则识别出的明确协调问句分别检索；过滤弱相关子结果，对有依据的子问答与无依据的子问分别生成提示，不进行 LLM 查询改写。
- 性能日志：`ask_retrieval_timing` 与 `ask_phase_timing` 记录检索、生成、引用校验耗时及命中/子问题计数，不写问题正文。
- 前端：主界面 5 页，管理后台 7 个模块；后台操作需登录，接口不可用时提示错误。

## 目录与分工映射

| 分工 | 负责目录 | 交付物 |
|---|---|---|
| A · 数据 | `kb/`、`data/`、`eval/` | 知识库、评测集、指标 |
| B · 后端 | `agent/`、`retrieval/` | 接口、检索、生成、向导 |
| C · 前端 | `web/` | 主界面 5 页、后台 7 模块、校园内容管理、出处、通知、看板、日志管理 |
| D · 材料 | `docs/` | 申报书、PPT、视频、答辩 |

## 非目标

- 不做教务系统对接，不查个人成绩、不代选课。
- 不采集个人信息，知识库只使用公开文件。
- 首版只覆盖少量高频事项，不做全科覆盖。
- 校园内容使用嵌入式 SQLite，不需单独部署数据库服务；首版不引入消息队列或分布式缓存。

## 待确认

见 `TODO.md`。
