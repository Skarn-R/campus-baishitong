# 校园百事通

面向桂电南宁研究院师生的校园事务智能问答与办事向导项目，参加“弘毅杯”AI 创新实践大赛。系统以校园制度和办事资料为依据，提供可追溯引用的检索问答、逐步收集信息的办事向导、校园信息浏览、通知和管理后台。

GitHub 仓库：[Skarn-R/campus-baishitong](https://github.com/Skarn-R/campus-baishitong)

## 项目组成

仓库中包含多个不同用途的子项目：

| 路径 | 作用 | 状态 |
|---|---|---|
| `campus-guide/` | 当前主项目，FastAPI 后端、Streamlit 前端、RAG 检索与知识库管理 | 主要开发目标 |
| `app/` | 早期可运行 MVP，使用 Python 标准库 HTTP 服务和原生网页 | 演示兜底与历史实现参考 |
| `prototype/` | 静态 HTML 页面原型 | 仅供界面参考，无后端 |
| `_work/` | 申报书与示意图相关辅助脚本 | 不属于运行时 |
| `CampusManager/` | 本机 Windows C# 服务管理工具及其构建产物 | 被 Git 忽略，不属于主应用运行时 |
| `附件/`、根目录办公文档 | 比赛与项目参考材料 | 本地资料 |

新功能默认在 `campus-guide/` 实现。旧版 `app/` 与主项目是两套独立程序，不共享运行时或业务模块。

## 技术栈与运行环境

主项目使用 Python 3.11，后端为 FastAPI 和 Uvicorn，前端为 Streamlit。检索采用 Chroma 持久化向量集合与 BM25 双路召回，默认嵌入是本地字符哈希，融合采用 RRF，重排采用词面重合评分。AI 智能问答通过 DeepSeek 兼容接口调用模型。没有配置密钥时，用户可以直接选择资料检索。

知识库支持 PDF、Word、TXT 和 Markdown 资料解析。PyMuPDF 用于 PDF，python-docx 用于 Word；知识库 SQLite 保存办事事项和发布批次，SQLite 保存校园速查与校园生活内容。日志使用 JSON Lines 文件，评测脚本通过 HTTP 调用问答接口。

主要依赖版本范围见 `campus-guide/requirements.txt`。可选的 `sentence-transformers` 用于 BGE 本地嵌入，默认依赖集不要求安装它。系统不需要独立部署 Chroma 服务，项目以嵌入式 `PersistentClient` 使用 Chroma。

## 安装与启动

以下命令以 Windows PowerShell 或命令提示符为例：

```bat
cd campus-guide
py -3.11 -m venv .venv
.venv\Scripts\activate
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
copy .env.example .env
```

在 `.env` 中按需配置 DeepSeek API 密钥和管理员口令。密钥和本地原件不得提交。新资料通过管理后台上传，经预览确认后发布。备份和恢复步骤见知识库维护手册。

分别启动后端和前端：

```bat
.venv\Scripts\python.exe -m uvicorn agent.api:app --reload --port 8000
```

```bat
.venv\Scripts\python.exe -m streamlit run web/app.py
```

后端默认监听 `http://127.0.0.1:8000`，接口交互文档位于 `/docs`。前端默认监听 `http://localhost:8501`。macOS/Linux 环境使用 `.venv/bin/` 下的可执行文件替换 Windows 的 `.venv\Scripts\` 路径。

测试需从 `campus-guide/` 目录运行：

```bat
.venv\Scripts\python.exe -m pytest -q
```

评测需要启动后端并会产生模型用量。原有基线使用 `eval.run_eval`。双模式对照使用同一批问题请求资料检索、原有问答和智能问答。以下命令先试跑 3 题，去掉 `--limit 3` 可评测全部 60 题。

```bat
.venv\Scripts\python.exe -m eval.run_comparison --limit 3
```

## 对话与资料检索

| 使用方式 | 适用场景 | 处理方式 |
|---|---|---|
| AI 智能问答（默认） | 一次咨询多件事、口语提问、连续追问 | 模型自主调用检索、读取全文或向用户澄清，回答只依据本轮检索到的资料。正文逐句核验并标注出处，未通过核验的句子保留并提示“请核对原文” |
| 资料检索 | 查找文件原文、核对条款、离线演示 | 直接查询本地知识库，按文档展示命中片段、章节和页码，大语言模型调用为零 |

智能问答会按已发布事项的名称和别名匹配向导入口。初次使用时目录为空，管理员需先配置并发布事项。普通问答和资料检索可独立使用。

升级时先备份知识库，停止旧服务并同步更新前后端。后端启动自动执行迁移 008、009，无需重建索引。旧向导会话失效，三个示例不会导入。详见[批量发布说明](campus-guide/docs/knowledge.md)和[向导使用说明](campus-guide/docs/guide.md)。

等待 AI 回答时可查看当前阶段和已用时间，随时停止或用原问题切换资料检索。停止后保留已核验的正文和出处。每条结果下方也可用另一种模式查看同一个问题。模型不可用时可重试或手动切换。资料检索独立查询，AI 追问使用本次会话近期的问题与主题。点击“新对话”清空问答历史。智能问答会按处理阶段把问题、必要的追问上下文和选取的资料传给配置的模型服务。

## 核心功能

- 智能问答由 `agent/qa/` 实现的工具调用式检索 Agent 完成：`engine.py` 循环调用模型，模型通过 `search_policy`、`read_document`、`ask_user` 自主检索、阅读或澄清；`evidence.py` 对本轮工具结果统一编号，`retrieval/cite.py` 轻量核验引用。每轮最多 4 次模型调用、总时限 60 秒，剩余 20 秒时强制作答。接口为 `POST /api/ask`，支持 JSON 与 SSE。配置、限额和评测见[问答维护说明](campus-guide/docs/qa.md)。
- 知识库管理支持批量上传、原件和切块预览、确认发布、定时生效、回收站、持久化任务和索引维护。支持中文网页头和英文 Markdown 元数据，本地识别文档标题、发布部门、发布日期、生效日及失效日。缺少明确生效日时，管理端依次采用发布日期、北京时间上传日。过期文档禁止发布。详见[识别与审核规则](campus-guide/docs/knowledge.md#元数据识别与审核)。
- 办事向导：按顺序收集非敏感条件，最后一步核对提交后自动生成带出处的办理建议。
- 校园内容：速查与校园生活内容独立存于 SQLite，前台浏览，管理端按版本提交修改。
- 通知、反馈、天气、日志和评测：提供对应 API 与管理界面。天气使用 Open-Meteo，其余尚未接通数据源的校历、电话和空教室工具返回 501。
- 管理后台：管理员认证后管理知识库、批量发布、办事向导、通知、校园内容、入库任务、评测看板和日志。

## 架构与数据流

依赖方向由入口向知识层单向流动：

```text
Streamlit web/
      │ HTTP
      ▼
FastAPI agent/api/ ──▶ agent/ 编排、生成、办事状态机与工具
      │                         │
      │                         ▼
      └──────────────────▶ retrieval/ 检索与引用校验
                                │
                                ▼
                          kb/ 解析、清洗、切块与治理
                                │
                                ▼
                   原始资料 → 知识块 → Chroma + BM25
```

`web/` 和 `eval/` 通过 HTTP 使用后端。`kb/` 不应反向依赖 `agent/` 或 `retrieval/`。接口请求与响应模型集中在 `agent/api/models.py`，应用入口负责装配各业务路由。结构化解析、切块和引用数据由 SQLite 统一管理，Chroma 索引可从库中重建。

## 开发文档

- [AGENTS.md](AGENTS.md)：开发约定、依赖边界、关键入口和验证命令。
- [接口契约](campus-guide/docs/api.md)：路由、请求和响应字段。
- [架构说明](campus-guide/docs/architecture.md)：分层职责、依赖方向和主要数据流。
- [知识库迁移与维护](campus-guide/docs/knowledge.md)
- [评测报告](campus-guide/eval/report.md)：最近一次生成的基线评测数据与判定口径。
- [评测题库字段说明](campus-guide/data/eval/README.md)：评测 CSV 的字段定义。

## 当前边界

评测题仍包含示例资料，示例内容不应被当作学校正式规定。正式资料到位后需复核事项配置、来源信息和评测题。当前默认嵌入和重排均为词面方法，不是语义模型。会话与管理员令牌存在进程内存中，服务重启后失效。切换嵌入模型后必须全量重建向量索引。手机端适配尚未完成实测。
