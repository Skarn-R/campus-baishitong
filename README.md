# 校园百事通 · 桂电南宁研究院校园事务智能体

面向桂电南宁研究院师生的 RAG 校园事务问答与办事向导系统，参加“弘毅杯”AI 创新实践大赛。

问一句“差旅费报销要多久内提交”，系统从校园制度文件里检索依据、逐句标注出处、给出置信度，材料不足时直接拒答而不是猜。办事类问题（报销、校园卡补办、缓考）走多轮向导，逐个槽位问清后输出步骤与材料清单。

- 后端：Python 3.11 + FastAPI + Chroma + BM25
- 前端：Streamlit（对话 / 办事向导 / 校园速查 / 校园生活 / 管理后台）
- 模型：DeepSeek（未配置 Key 时自动降级为抽取式回答，仍可演示）

---

## 一、仓库结构

```text
南宁院AI赛项目/
├── campus-guide/        ← 当前开发目标：FastAPI + Streamlit + Chroma 的 RAG 应用
├── app/                 ← 可运行的旧版 MVP：零第三方依赖，标准库 HTTP 服务，作为演示兜底
├── prototype/           ← 静态设计稿 index.html，只有页面跳转，没有后端
├── _work/               ← 生成申报书与示意图的脚本，不属于运行时
├── README.md            ← 本文件：项目总入口
└── CLAUDE.md            ← 给 AI 编码助手的仓库约定与命令速查
```

两套实现的关系：`campus-guide/` 是正式作品与答辩主体；`app/` 是早期可运行版本，零依赖、能在任何环境直接跑起来，用于现场兜底和对比说明演进过程。新功能只在 `campus-guide/` 里做。

---

## 二、campus-guide 目录与分层

```text
campus-guide/
├── kb/           知识层：解析 → 清洗 → 切块 → 建索引 → 通知与文档治理
├── retrieval/    检索层：嵌入、双路召回、RRF、重排、引用校验
├── agent/        编排层：意图路由、生成、会话、办事状态机、工具、接口
│   └── api/      ← 接口包（按业务域拆分的 router）
├── web/          入口层：Streamlit 五页主界面 + 七模块管理后台
├── eval/         评测：题库、评估脚本、报告
├── data/         原始资料、解析文本、知识块、评测集、运行时数据
├── docs/         接口契约 api.md、架构说明 architecture.md
├── tests/        契约、冒烟、知识库、检索、通知、向导、日志、评测测试
├── config.py     配置唯一入口
├── prompts/      回答铁律提示词
└── *.bat         一键启动 / 停止 / 端口检查脚本
```

依赖方向严格单向，禁止反向依赖：

```text
web/app.py  ──HTTP──▶  agent/api/  ──▶  agent/{router,generate,sop,tools}
                                            │
                                            ▼
                                  retrieval/service.py
                                            │
                    retrieval/{hybrid,rerank,cite,store,embed}
                                            │
                                  kb/{parse,clean,chunk}
```

---

## 三、功能模块

### 3.1 检索问答（核心）

一次 `/api/ask` 的完整链路：

```text
意图路由（qa / procedure / chitchat / invalid）
   → 跨文档问句拆分（仅识别“A和B分别……”这类明确结构）
   → 向量召回 + BM25 召回 → RRF 融合 → 词面重排
   → 分数低于阈值：弱命中给澄清追问，无命中直接拒答
   → DeepSeek 流式生成（失败或断流自动降级为抽取式）
   → 逐句引用校验（出处标注 + 词面重合 + 数字一致性）
   → 三档置信度 → 结构化回答卡片
```

- **材料约束**：模型只依据检索到的材料作答，每句必须带 `[n]` 出处，不得用常识补充事实。
- **拒答优先于猜测**：材料没有明确给出被问字段时，输出“这个我暂时没查到相关规定”，不给推测答案。
- **引用校验**：检查每句是否标了出处、句内数字能否在被引块中找到、词面覆盖率是否达标（≥0.34）。

### 3.2 知识库

| 环节 | 实现要点 |
|---|---|
| 解析 | PDF（逐页保留页码）、Word（段落+表格）、txt/md；无文字层明确提示需要 OCR |
| 清洗 | 去页码行、装饰行、压缩空白 |
| 切块 | 按“第X章 / 第X节 / 一、 / （一）”四级标题切节，块 400 字、重叠 80 字；短块并入上一块而非丢弃 |
| 元数据 | 13 字段 `ChunkMetadata`，全库、检索、引用、评测共用 |
| 索引 | Chroma 持久化集合 + BM25 内存索引，双路召回 |
| 治理 | 上传即异步入库；同标题且生效日期更晚的旧版标“已被替代”；禁用只标“已失效”并从检索排除，不物理删除 |

### 3.3 办事向导

差旅费报销、校园卡补办、缓考三个事项由 `agent/sop/matters/*.yaml` 驱动，槽位状态机逐项追问，支持“上一步”“重来”“取消/换话题”，完成后输出步骤、材料清单、办理地点与时限，可导出清单。

**注意**：当前 YAML 内容基于项目示例资料，页面已醒目标注“示例草稿，非学校正式规定”；地点、电话、标准一律写“资料未提供”，不猜。

### 3.4 校园内容、工具、通知与反馈

- 校园速查与校园生活：通过分类宫格查看条目，支持按分类名、简介、标题、地点或内容搜索。数据独立保存在 SQLite（默认 `data/campus.sqlite3`），不参与问答检索。带“示例”标记的内容不代表正式校园信息。

- 天气：`GET /api/tools/weather?city=南宁` 调用 Open-Meteo，免 Key；网络/超时/数据异常均结构化降级为 `available=false`，不伪造数据。城市必填，不默认校区。
- 校历 / 电话 / 空教室：数据源待确认，接口返回 `501`。
- 通知：管理员手动发布 + 文档入库/替代/禁用自动生成；分类、置顶、截止日期，过期自动从前台消失。
- 反馈：每张回答卡片可 👍/👎，按 `msg_id` 只保留最新一条，不采集身份与 IP。

### 3.5 管理后台

登录后侧栏切换为七模块：概览 / 知识库管理 / 通知管理 / 校园内容管理 / 入库任务 / 评测看板 / 日志管理。

- 校园内容管理：按栏目增删改分类和条目、标记示例，删除前需确认。版本冲突时重新加载后再编辑。

- 认证：`ADMIN_PASSWORD` 明文或优先使用的 scrypt `ADMIN_PASSWORD_HASH`，登录换取内存 token（默认 8 小时），后续请求带 `X-Admin-Token`；同 IP 连续 10 次失败锁定 15 分钟。
- 限流：问答每 IP 令牌桶 20 次/分钟。
- 日志：按日 JSON Lines（`logs/app-YYYY-MM-DD.log`），保留 14 天；访问日志只记方法/路径/状态码/耗时/请求 ID，不记问题原文与 IP。

### 3.6 评测

`eval/run_eval.py` 只通过 HTTP 调 `/api/ask`，支持 7 种跑法：完整系统、无检索直答、无引用要求，以及仅向量 / 仅 BM25 / 关 RRF / 关重排四项消融。判定全用规则（人工标注要点覆盖率 ≥0.6、拒答话术、引用校验无问题），不调用模型判分。

产物：`per_question.csv`、`summary.json`、`run_meta.json`、`report.md`。

---

## 四、接口总览

Base URL：`http://127.0.0.1:8000`，交互文档 <http://127.0.0.1:8000/docs>。
共 **27 个唯一路径 / 31 个操作**，完整字段见 [docs/api.md](campus-guide/docs/api.md)。

### 4.1 运维

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查，返回状态与版本 |
| GET | `/api/stats` | 文档数、块数、模型是否可用、近期平均延迟 |
| POST | `/api/feedback` | 提交回答反馈，同 `msg_id` 覆盖最新 |

### 4.2 检索与问答

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/search` | 混合检索，返回知识块与分数 |
| POST | `/api/ask` | 问答主入口；`stream=true` 走 SSE，`ablation` 用于评测消融 |

SSE 事件序：`meta → delta* → citations? → final`，出错为 `error`。正文流式输出后，只有存在通过校验的引用才发送一次 `citations`。展示答案和出处以 `final` 为准，不把检索候选当作引用。

### 4.3 办事向导

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/matters` | 可办理事项列表 |
| POST | `/api/sop/start` | 开始向导，返回第一个槽位问题 |
| POST | `/api/sop/{session_id}/step` | 提交槽位回答，支持「上一步 / 重来 / 取消」 |
| POST | `/api/sop/{session_id}/cancel` | 终止向导 |

### 4.4 工具

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/tools/{name}` | `weather` 已接通；`calendar` / `contact` / `classroom` 返回 501 |

### 4.5 知识库管理（需 `X-Admin-Token`）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/upload` | 上传文档，创建异步入库任务 |
| POST | `/api/ingest` | 全量/增量重新入库 |
| GET | `/api/docs` | 文档清单（公开，供问答页展示出处） |
| GET | `/api/docs/{doc_id}/chunks` | 切块预览 |
| POST | `/api/docs/{doc_id}/disable` | 标记失效并从检索排除 |
| GET | `/api/admin/tasks` | 入库任务列表 |
| GET | `/api/admin/tasks/{task_id}` | 单任务详情 |

### 4.6 通知

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/notices` | 对外列表，只返回上线且未过期，置顶优先 |
| GET | `/api/admin/notices` | 管理端列表，含已下线与已过期 |
| POST | `/api/admin/notices` | 发布通知 |
| PUT | `/api/admin/notices/{notice_id}` | 编辑、上线/下线、置顶 |
| DELETE | `/api/admin/notices/{notice_id}` | 删除通知 |

### 4.7 管理认证

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/admin/login` | 口令换 token，默认 8 小时 |
| POST | `/api/admin/logout` | 撤销当前 token |

### 4.8 日志与评测

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/admin/logs` | 日志文件列表与目录占用 |
| GET | `/api/admin/logs/{name}` | 读取最近 N 行，可按级别/事件/关键词筛选 |
| DELETE | `/api/admin/logs/{name}` | 删除单日日志 |
| DELETE | `/api/admin/logs` | 清空全部日志 |
| GET | `/api/eval/summary` | 评测汇总，无结果时 `available=false` |

### 4.9 校园内容

`section` 为 `quick`（校园速查）或 `life`（校园生活）。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/campus/{section}` | 公开读取栏目版本、分类及条目 |
| PUT | `/api/admin/campus/{section}` | 需 `X-Admin-Token`，携带 `revision` 整栏保存；版本冲突返回 409 |

### 4.10 后端代码组织

接口不再堆在单个文件里，`agent/api/` 按业务域拆分：

```text
agent/api/
├── __init__.py     组装 app、访问日志中间件、启动预热
├── models.py       全部请求/响应模型（字段唯一来源）
├── common.py       运行时状态、知识库加载、入库任务、结构化日志
├── security.py     口令校验、令牌签发、require_admin
├── ask_flow.py     路由→检索→生成→引用校验的流程编排
└── routers/
    ├── ops.py      /api/health、/api/feedback、/api/stats
    ├── search.py   /api/search
    ├── ask.py      /api/ask（含 SSE 与限流）
    ├── sop.py      办事向导
    ├── tools.py    工具
    ├── kb.py       知识库管理
    ├── notices.py  通知
    ├── campus.py   校园速查与校园生活
    ├── auth.py     管理认证
    ├── logs.py     日志管理
    └── eval.py     评测汇总
```

新增接口的固定步骤：`models.py` 加模型 → 对应 router 注册 → 同步 `docs/api.md` → `pytest`（`tests/test_api_routers.py` 会校验路由是否都挂上、总量是否仍为 25/29）。

---

## 五、快速开始

```bat
cd campus-guide
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

```bat
REM 建库（先把资料放进 data/raw）
.venv\Scripts\python.exe -m kb.build_all --raw-dir data/raw --mode full

REM 后端
.venv\Scripts\python.exe -m uvicorn agent.api:app --reload --port 8000

REM 前端（另开窗口）
.venv\Scripts\python.exe -m streamlit run web/app.py
```

Windows 下也可以双击 `campus-guide/manage.bat` 一键启动 / 停止 / 检查状态。

macOS / Linux 把 `.venv\Scripts\` 换成 `.venv/bin/`。详细说明见 [campus-guide/README.md](campus-guide/README.md)。

旧版兜底演示（零依赖）：

```bat
cd app
python server.py
```

---

## 六、当前状态

- 测试：在 `campus-guide/` 运行 `python -m pytest -q`（契约、冒烟、知识库、检索、校园内容、通知、向导、工具、反馈、日志、评测、路由守卫）。
- 知识库：3 篇示例文档 / 16 个知识块，Chroma 1.5.9。
- 最近一次完整评测（2026-12-11 22:29—23:03，30 题 × 7 模式 = 210 条）：完整系统答案要点达标率 **83.33%**、出处命中率 **91.67%**、拒答正确率 **83.33%**、引用校验通过率 **76.67%**、平均延迟 **7582 ms**；仅 BM25 与仅向量组达标率同为 83.33%，比完整系统延迟低 1.6—2.2 秒。本批 0 请求错误、仅 1 条抽取式降级，可作为**本次基线**；详见 [评测报告](campus-guide/eval/report.md)。

### 已知限制

- 嵌入是字符 bigram 哈希（512 维）、重排是词面重合打分，两者都不是语义模型；可选 `EMBEDDING_PROVIDER=bge` 升级，切换后必须全量重建索引。
- 办事事项 YAML 与 30 道评测题都基于示例资料，正式校园资料到位后需复核并扩题。
- 校历 / 电话 / 空教室工具待确认数据源，仍返回 501。
- 会话与管理员 token 存在进程内存，服务重启即失效；多进程部署需换共享存储。
- 手机端自适应未实测。

---

## 七、文档索引

| 文档 | 内容 |
|---|---|
| [campus-guide/README.md](campus-guide/README.md) | 安装、启动、配置、评测复现步骤 |
| [campus-guide/docs/api.md](campus-guide/docs/api.md) | 接口契约：全部路径与字段 |
| [campus-guide/docs/architecture.md](campus-guide/docs/architecture.md) | 分层、依赖方向、接口分包、非目标 |
| [campus-guide/TODO.md](campus-guide/TODO.md) | 已确认决策、实现清单、已知风险 |
| [campus-guide/eval/report.md](campus-guide/eval/report.md) | 评测方法与实测指标 |
