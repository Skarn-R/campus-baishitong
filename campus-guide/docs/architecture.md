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

- 评测通过 HTTP 调用问答、资料检索与统计接口。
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

`agent/api/` 定义接口契约，每个业务域使用一个路由模块。

| 文件 | 业务域 | 路径 |
|---|---|---|
| `routers/ops.py` | 运维 | `GET /api/health`、`POST /api/feedback`、`GET /api/stats` |
| `routers/search.py` | 检索 | `POST /api/search` |
| `routers/ask.py` | 问答 | `POST /api/ask`、`POST /api/ask/{request_id}/cancel` |
| `routers/sop.py` | 办事向导 | `GET /api/matters`、`POST /api/sop/*` |
| `routers/tools.py` | 工具 | `GET /api/tools/{name}` |
| `routers/kb.py` | 知识库管理 | `/api/upload`、`/api/ingest`、`/api/docs*`、`/api/admin/tasks*` |
| `routers/notices.py` | 通知 | `GET /api/notices`、`/api/admin/notices*` |
| `routers/campus.py` | 校园内容 | `GET /api/campus/{section}`、`PUT /api/admin/campus/{section}` |
| `routers/auth.py` | 管理认证 | `POST /api/admin/login`、`POST /api/admin/logout` |
| `routers/logs.py` | 日志管理 | `/api/admin/logs*` |
| `routers/eval.py` | 评测 | `GET /api/eval/summary` |

新增接口时先在 `models.py` 定义模型，再注册路由并同步 `docs/api.md`。`tests/test_api_routers.py` 校验 28 个唯一路径和 32 个 HTTP 操作。

## 校园内容

校园速查（`quick`）和校园生活（`life`）使用独立的分类和条目，不进入问答检索链路。`kb/campus.py` 首次按栏目从 `kb/campus_samples.json` 初始化 SQLite，默认写入 `data/campus.sqlite3`，可通过 `CAMPUS_DB_PATH` 设置。示例条目以 `is_sample` 标识。

前端公开读取栏目，在分类宫格中搜索并查看详情。管理端以 `X-Admin-Token` 和读取时的 `revision` 提交整栏分类与条目。版本不一致时返回 409，管理员应重新加载后再编辑。

## 问答数据流

对话入口在提交时固定查询模式。资料检索通过 `/api/search` 返回候选原文。新版问答显式设置 `profile=smart`，省略时走兼容流程。路由层对 JSON、SSE 共用事件生成器。问答默认每个来源 IP 每分钟 20 次，多用户通过同一个 Streamlit 服务访问时可能共享该额度。

1. `agent/conversation.py` 从当前会话接受有限的主题和近期问题。每轮重新检索，历史回答不进入证据集。
2. `agent/query_planner.py` 优先用规则识别单事项和明确分隔的多事项。规则无法确定事项、需要理解指代或检索弱命中时，最多请求模型规划一次。规划结果经 Pydantic 校验，事项 ID 对照 YAML 核实。泛问报销时先澄清费用类型。
3. 事项 YAML 可配置 `search_terms`，按所问字段补充短检索词，保留首个查询并遵守每项查询上限。仅知识块可作为事实依据。`agent/evidence.py` 各事项独立检索，按知识块去重、轮流分配，再按任务记录允许引用的全局编号。
4. `agent/api/smart.py` 汇总可回答事项，共享一次生成。`agent/stream_parser.py` 保留跨分片边界的任务标签、句子与出处。`retrieval/cite.py` 按本项证据检查引用、数字、单位和词面支撑。模型中断时保留已核验内容。
5. `web/chat_stream.py` 后台读取 SSE，有界队列把事件交给 Streamlit 页面片段。停止、切换资料检索或离开对话会请求取消。若尚未收到凭证，直接关闭 SSE。`web/chat.py` 显示分项与向导入口，点击后仅提交事项 ID，办事向导保留独立的槽位会话。

| 配置 | 默认值 | 作用 |
|---|---:|---|
| `ASK_TOTAL_TIMEOUT`、`PLANNER_TIMEOUT` | 60、20 秒 | 单轮总预算和模型规划调用预算 |
| `LLM_CONNECT_TIMEOUT`、`LLM_FIRST_CONTENT_TIMEOUT`、`LLM_STREAM_IDLE_TIMEOUT` | 8、25、15 秒 | 智能问答的连接、生成首个有效正文和正文流空闲预算，均受单轮剩余时间限制 |
| `LLM_MAX_CONCURRENCY`、`LLM_QUEUE_TIMEOUT`、`SMART_RETRIEVAL_WORKERS` | 4、5 秒、4 | 同步与异步模型请求共用的进程内并发额度、排队预算和智能问答检索线程数 |
| `LLM_MAX_CONNECTIONS`、`LLM_MAX_KEEPALIVE_CONNECTIONS`、`LLM_KEEPALIVE_EXPIRY` | 8、4、30 秒 | HTTP 连接池大小、空闲连接上限和保留时间 |
| `SSE_HEARTBEAT_INTERVAL` | 2 秒 | 流式问答等待期间的心跳间隔 |
| `SMART_MAX_TASKS`、`SMART_MAX_QUERIES_PER_TASK` | 5、2 | 每轮事项数、各项查询表达数 |
| `SMART_MAX_EVIDENCE` | 10 | 去重后总证据预算，至少留出每项一个名额 |
| `CHAT_CONTEXT_TURNS`、`CHAT_CONTEXT_MAX_CHARS` | 3、1500 | 近期对话轮数与字符预算 |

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
- 编排层使用规则路由和材料约束生成。模型不可用时，智能问答提供切换入口，兼容问答沿用抽取式兜底。
- 管理认证：`.env` 的 `ADMIN_PASSWORD` 明文兼容值或 `ADMIN_PASSWORD_HASH` scrypt 哈希 + 内存 token（默认 8h）+ `X-Admin-Token`；当前受保护接口要求二者至少配置一个。
- 知识库管理：异步上传任务、单文档增量索引、同标题自动版本替代、禁用/切块预览。
- 接口覆盖 28 个唯一路径、32 个 HTTP 操作。天气接入 Open-Meteo，校历、电话和空教室暂返回 501。
- 智能问答的逐句模式通过 SSE 发送正文及出处，正常结束时以 `final` 为准。断流或取消时，前端保留已收到的核验内容。进度反映当前实际处理阶段，计时从提交开始。
- FastAPI 生命周期管理智能问答的异步模型连接池及检索线程池。兼容问答使用同步客户端，两条路径共享模型并发额度。智能问答仅在上游输出有效正文前重试连接失败、429、502、503，读超时和开始生成后的断流不重放。`agent/api/ask_sessions.py` 在本进程管理取消，主动取消及 SSE 断开会停止上游读取。已经在运行的同步检索会执行完毕，取消后不会继续调用模型。网关内部是否停止计算由服务商决定。
- 通知：`kb/notices.py` 存储，`data/notices.json`；手动发布 + 文档入库/替代/禁用自动生成；侧栏显示最新 3 条，详情与“全部通知”用弹窗。
- 配置：`campus-guide/config.py` 统一加载 `.env` 并读取全部键；后端、知识库管理与前端都从这里取配置，不再直接读 `os.environ`。
- 日志：HTTP 中间件输出结构化访问日志（方法/路径/状态码/耗时/请求 ID，不含问题原文与 IP）；检索不足、模型失败、天气降级写 warn。
- 评测：`data/eval/questions.csv` 提供 30 道示例题；`eval/run_eval.py` 通过 HTTP 执行 7 种模式，产物写入 `eval/results/` 并自动生成 `eval/report.md`（10 列指标表 + 口径与限制章节，全部由脚本产出）。2026-12-11 完整复测 210 条、0 请求错误、仅 1 条降级，完整系统要点达标率 83.3%；`GET /api/eval/summary` 供看板读取。
- 多事项规划采用 `prompts/planner.txt`，分项生成采用 `prompts/smart_answer.txt`。原有正则拆分继续供兼容流程和规划格式错误时使用。智能问答可选择接收 SSE 进度，详见 [接口契约](api.md)。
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

## 版本验证

对照评测在 `eval/results/comparison/` 独立存放，详见 [评测题库说明](../data/eval/README.md)。
