# 校园百事通 · 架构说明

## 分层

| 层 | 目录 | 职责 |
|---|---|---|
| 入口层 | `web/` | 主界面：对话 / 办事向导 / 校园速查 / 校园生活 / 管理后台；后台独立侧栏：概览 / 知识库管理 / 办事向导管理 / 通知管理 / 校园内容管理 / 入库任务 / 评测看板 / 日志管理。仅通过 HTTP 访问后端，后台需登录 |
| 编排层 | `agent/` | 问答 Agent（`agent/qa/`）、会话、办事状态机、工具调用 |
| 检索层 | `retrieval/` | 双路召回、RRF、重排、轻量引用核验 |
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
    ├── common.py              运行时状态、知识库服务绑定、日志
    ├── security.py            口令校验、令牌签发、require_admin
    ├── ask_sessions.py        流式取消跟踪
    ├── smart_runtime.py       异步 HTTP 池与受控检索线程池
    └── routers/               search / ask / sop / tools / kb / notices / campus / auth / logs / eval / ops
    │
    ▼
agent/qa/（问答 Agent） · agent/sop/engine.py · agent/tools/
    │
    ▼
retrieval/service.py
    │
    ▼
retrieval/hybrid.py · retrieval/rerank.py · retrieval/cite.py
    │
    ▼
kb/structure.py · kb/structured_chunks.py · kb/repositories.py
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
| `routers/sop_admin.py` | 事项配置及发布 | `/api/admin/sop/matters` |
| `routers/sop.py` | 办事向导 | `GET /api/matters`、`POST /api/sop/*` |
| `routers/tools.py` | 工具 | `GET /api/tools/{name}` |
| `routers/kb.py` | 公开文档与历史引用 | `/api/docs`、`/api/citations/{chunk_id}` |
| `routers/kb_admin.py` | 知识库管理 | `/api/admin/kb/*` |
| `routers/notices.py` | 通知 | `GET /api/notices`、`/api/admin/notices*` |
| `routers/campus.py` | 校园内容 | `GET /api/campus/{section}`、`PUT /api/admin/campus/{section}` |
| `routers/auth.py` | 管理认证 | `POST /api/admin/login`、`POST /api/admin/logout` |
| `routers/logs.py` | 日志管理 | `/api/admin/logs*` |
| `routers/eval.py` | 评测 | `GET /api/eval/summary` |

新增接口时定义模型、注册路由并同步 `docs/api.md`。`tests/test_api_routers.py` 校验路径和操作。

## 校园内容

校园速查（`quick`）和校园生活（`life`）使用独立的分类和条目，不进入问答检索链路。`kb/campus.py` 首次按栏目从 `kb/campus_samples.json` 初始化 SQLite，默认写入 `data/campus.sqlite3`，可通过 `CAMPUS_DB_PATH` 设置。示例条目以 `is_sample` 标识。

前端公开读取栏目，在分类宫格中搜索并查看详情。管理端以 `X-Admin-Token` 和读取时的 `revision` 提交整栏分类与条目。版本不一致时返回 409，管理员应重新加载后再编辑。

## 问答数据流

对话入口在提交时固定查询模式。资料检索通过 `/api/search` 返回候选原文。智能问答请求 `POST /api/ask`，只传 `query`、`history`、`stream`。路由层对 JSON、SSE 共用事件生成器。问答默认每个来源 IP 每分钟 20 次，多用户通过同一个 Streamlit 服务访问时可能共享该额度。详见[问答维护说明](qa.md)。

1. `agent/qa/guard.py` 拦截隐私和违规输入。`agent/qa/history.py` 规范化前端携带的历史（4 轮、3000 字），历史不作证据。
2. `agent/qa/engine.py` 组装 system 提示、已发布事项目录、历史和问题，进入 Agent 循环：每轮最多 4 次模型调用、60 秒，模型通过 `search_policy`、`read_document`、`ask_user` 自主检索、阅读或澄清。
3. `agent/qa/evidence.py` 对本轮工具结果统一编号，只有这些编号可被引用。
4. `agent/qa/stream.py` 逐句切分，`retrieval/cite.py` 轻量核验引用编号与数字，未通过的句子保留并标注。收尾时复核出处是否仍有效，解析追问与向导建议。模型中断时保留已推送内容。
5. `web/chat_stream.py` 后台读取 SSE，有界队列把事件交给 Streamlit 页面片段。停止、切换资料检索或离开对话会请求取消。`web/chat.py` 渲染连续回答、来源、澄清选项、追问与向导入口，点击向导入口仅提交事项 ID，办事向导保留独立的槽位会话。`agent/sop/generation.py` 产出 `GuideSpec`，复用问答引擎。详见[向导说明](guide.md)。

| 配置 | 默认值 | 作用 |
|---|---:|---|
| `QA_TOTAL_TIMEOUT`、`QA_MAX_MODEL_CALLS` | 60 秒、4 | 单轮问答的总时限和模型调用上限 |
| `QA_MAX_EVIDENCE`、`QA_FORCE_ANSWER_SECONDS` | 40、20 秒 | 证据簿上限；剩余时间不足时强制作答 |
| `ASK_TOTAL_TIMEOUT` | 60 秒 | 办事向导生成预算 |
| `LLM_CONNECT_TIMEOUT`、`LLM_FIRST_CONTENT_TIMEOUT`、`LLM_STREAM_IDLE_TIMEOUT` | 8、25、15 秒 | 模型的连接、生成首个有效正文和正文流空闲预算，均受单轮剩余时间限制 |
| `LLM_MAX_CONCURRENCY`、`LLM_QUEUE_TIMEOUT`、`SMART_RETRIEVAL_WORKERS` | 4、5 秒、4 | 模型请求的进程内并发额度、排队预算和检索线程数 |
| `LLM_MAX_CONNECTIONS`、`LLM_MAX_KEEPALIVE_CONNECTIONS`、`LLM_KEEPALIVE_EXPIRY` | 8、4、30 秒 | HTTP 连接池大小、空闲连接上限和保留时间 |
| `SSE_HEARTBEAT_INTERVAL` | 2 秒 | 流式问答等待期间的心跳间隔 |
| `CHAT_CONTEXT_TURNS`、`CHAT_CONTEXT_MAX_CHARS` | 4、3000 | 前端携带的历史轮数与字符预算 |

```text
公开原件 → 草稿及持久化解析任务
                 ↓
kb/structure.py → kb/structured_chunks.py → SQLite 处理版本
                                                   ↓
                                    管理员确认 → 索引准备和校验
                                                   ↓
                                             提交发布状态
                                                   ↓
                                   Chroma + BM25 → 检索及问答
```

## 当前实现状态

- 知识层以 SQLite 保存版本、解析结构、知识块、任务和事件。原件按内容摘要保存。应用层在 `agent/knowledge/` 协调解析、发布和索引。
- 检索层以有效语料构建 BM25，融合 Chroma、标题及条款召回。Hash 是默认嵌入，可切换本地 BGE。索引根据嵌入配置绑定，构建失败时保留旧集合。
- 编排层为工具调用式检索 Agent，只依据本轮检索到的材料作答。模型不可用时，智能问答提示用户手动切换资料检索，不做抽取式兜底。
- 管理认证：`.env` 的 `ADMIN_PASSWORD` 明文兼容值或 `ADMIN_PASSWORD_HASH` scrypt 哈希 + 内存 token（默认 8h）+ `X-Admin-Token`；当前受保护接口要求二者至少配置一个。
- 知识库管理支持预览发布、明确的版本替代关系、定时生效、禁用、回收站、在线数据清理和索引校验。操作及迁移流程见 [知识库维护](knowledge.md)。
- 元数据规则第 3 版增加标题建议。提取器依次检查文头、开头的标题块或独立标题、原文件名。`DraftIngestion._apply_suggestions` 统一处理首次解析和重新解析。旧记录缺少标题来源时，使用旧结构块复核自动标题，保留人工编辑值。
- `DraftIngestion.process` 在结构解析后、切块前调用 `kb.metadata.extractor.extract`。文头与正文候选保留来源块，`headers.py` 根据字段别名和本站栏目识别网页元数据。先解析有效期及相对起算依据，再处理发布日期占位、默认值和日期冲突。识别结果随处理版本、原文块、知识块及任务完成状态一起提交。人工填写优先。待发布稿重新解析时按原值和来源逐项检查，保护人工值及已确认版本。
- `kb.versions.check_publication` 在提交任务、预写向量前和发布事务内检查处理版本归属、修订号、日期及确认状态。首次发布失败会撤销草稿预写向量。错过全部有效期的待生效版本直接过期，保留尚有效的原版本。
- 天气接入 Open-Meteo，校历、电话和空教室暂返回 501。
- 智能问答通过 SSE 逐句发送已核验的正文及出处，正常结束时以 `final` 为准。断流或取消时，前端保留已收到的核验内容。进度反映当前实际处理阶段，计时从提交开始。
- FastAPI 生命周期管理问答的异步模型连接池及检索线程池。仅在上游输出有效正文前重试连接失败、429、502、503，读超时和开始生成后的断流不重放。`agent/api/ask_sessions.py` 在本进程管理取消，主动取消及 SSE 断开会停止上游读取。已经在运行的同步检索会执行完毕，取消后不会继续调用模型。网关内部是否停止计算由服务商决定。
- 通知：`kb/notices.py` 存储，`data/notices.json`；手动发布 + 文档入库/替代/禁用自动生成；侧栏显示最新 3 条，详情与“全部通知”用弹窗。
- 配置：`campus-guide/config.py` 统一加载 `.env` 并读取全部键；后端、知识库管理与前端都从这里取配置，不再直接读 `os.environ`。
- 日志：HTTP 中间件输出结构化访问日志（方法/路径/状态码/耗时/请求 ID，不含问题原文与 IP）；检索不足、模型失败、天气降级写 warn。
- 评测：`data/eval/questions.csv` 提供 30 道示例题；`eval/run_eval.py` 通过 HTTP 对照资料检索与智能问答两种模式，产物写入 `eval/results/` 并自动生成 `eval/report.md`（指标表含模型调用数、工具调用数、首句耗时，另有口径与限制章节，全部由脚本产出）；`GET /api/eval/summary` 供看板读取。基线分数基于示例材料，不代表正式资料上的质量。
- 性能日志：问答日志记录检索、生成、引用校验耗时及模型和工具调用数，不写问题正文。
- 前端：主界面 5 页，管理后台 8 个模块；后台操作需登录，接口不可用时提示错误。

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
- 向导覆盖范围取决于已发布事项和生效资料。
- 校园内容使用嵌入式 SQLite，不需单独部署数据库服务；首版不引入消息队列或分布式缓存。

## 版本验证

对照评测在 `eval/results/comparison/` 独立存放，详见 [评测题库说明](../data/eval/README.md)。
