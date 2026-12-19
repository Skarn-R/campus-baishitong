# 项目开发约定

本文件为仓库级开发说明。主项目是 `campus-guide/`。除非用户明确要求维护旧版程序或原型，新业务功能应在主项目实现。

## 目标与项目边界

- `campus-guide/` 是当前主应用，使用 Python 3.11、FastAPI、Streamlit、Chroma 与 BM25。
- `app/` 是早期独立 MVP，供演示兜底和行为参考。不要将其误认为主应用入口，也不要把新功能默认加到此处。
- `prototype/` 是没有后端的静态设计稿。
- `_work/` 是材料生成辅助脚本，不属于应用运行时。
- `CampusManager/` 是本机 Windows C# 服务管理工具，已被 `.gitignore` 排除，与 Python 主应用分离。

## 环境与命令

使用 Python 3.11 创建 `campus-guide/.venv`。部分依赖可能没有其他 Python 版本的兼容轮子。依赖清单为 `campus-guide/requirements.txt`，开发依赖文件 `requirements-dev.txt` 引入主依赖并添加 pytest。可选 BGE 嵌入需要另装 `sentence-transformers`。

在 `campus-guide/` 目录运行：

```bat
py -3.11 -m venv .venv
.venv\Scripts\activate
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
copy .env.example .env
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m compileall -q .
```

检查可重建索引的语料范围：

```bat
.venv\Scripts\python.exe -m kb.build_all --dry-run
```

启动后端和前端：

```bat
.venv\Scripts\python.exe -m uvicorn agent.api:app --reload --port 8000
.venv\Scripts\python.exe -m streamlit run web/app.py
```

两项服务分别运行。前端通过 `API_BASE_URL` 访问后端。测试从 `campus-guide/` 启动。完整评测需先启动后端。评测通过 HTTP 请求问答、资料检索及运行统计，业务实现仅在后端执行。

## 主项目目录与职责

```text
campus-guide/
├── agent/                 问答 Agent（qa/）、会话、向导、工具和 API
│   ├── api/               FastAPI 应用、模型、状态、安全与路由
│   │   └── routers/       按业务域拆分的接口模块
│   ├── sop/               动态事项目录、配置校验、存储和检索任务
│   └── tools/             天气、校历、电话、空教室工具适配器
├── retrieval/             嵌入、BM25/向量召回、RRF、重排和引用校验
├── kb/                    资料解析、清洗、切块、建库、文档治理、通知和校园内容存储
├── web/                   Streamlit 用户界面与管理后台
├── eval/                  通过 HTTP 执行评测、评分和报告生成
├── data/                  评测题库及运行时知识库数据位置
├── docs/                  接口契约与架构说明
├── prompts/               生成提示词与回答约束
├── tests/                 API 契约、检索、知识库、向导、工具和日志测试
├── config.py              环境变量与路径配置的唯一入口
├── requirements.txt       主依赖清单
└── pyproject.toml         项目信息与 pytest 配置
```

## 分层与依赖方向

```text
web/ ──HTTP──▶ agent/api/ ──▶ agent/ 编排与业务流程
                                   │
                                   ▼
                              retrieval/ ──▶ kb/

 eval/ ──HTTP──▶ agent/api/
```

- `web/` 与 `eval/` 仅通过 HTTP 使用应用，不直接调用业务模块。
- `agent/api/__init__.py` 创建 FastAPI 应用、装配路由、中间件和启动预热。
- `agent/api/models.py` 是 API 请求和响应模型的集中定义处。
- `agent/api/routers/` 按运维、问答、检索、向导、工具、知识库、通知、校园内容、认证、日志和评测拆分路由。
- `agent/qa/` 是问答引擎，见下文“核心执行链路”。
- `agent/api/common.py` 管理运行时状态及知识库服务绑定。
- `agent/api/security.py` 管理口令校验、token 签发与接口保护。
- `retrieval/service.py` 是检索服务门面；`retrieval/store.py` 集中管理 Chroma 客户端。
- `kb/structured_chunks.py` 定义结构化知识块和原文位置。知识层不得反向导入 `agent/` 或 `retrieval/`。

## 核心执行链路

### 问答

`web/app.py` 与 `web/chat.py` 在提交时固定模式，按历史消息自身的模式回放。资料检索仅调用 `POST /api/search`，独立于问答历史。智能问答请求 `POST /api/ask`，请求为 `{query, history, stream}`，历史由前端携带（4 轮、3000 字），后端无状态。

问答由 `agent/qa/` 实现为工具调用式检索 Agent：`guard.py` 拦截隐私与违规输入，`engine.py` 组装消息并循环调用模型，模型通过 `search_policy`、`read_document`、`ask_user` 自主检索、阅读或澄清。每轮最多 4 次模型调用、60 秒，剩余 20 秒时强制作答。`evidence.py` 对本轮工具结果统一编号，历史不作证据；`stream.py` 逐句切分，`retrieval/cite.py` 轻量核验引用编号与数字，未通过的句子保留并标注“请核对原文”，不删句。结果状态为 `answered`、`partial`、`clarify`、`refused`、`unavailable`、`interrupted`。模型故障需由用户手动切换检索，不做抽取式兜底。向导由 `agent/sop/engine.py` 匹配 SQLite 中的已发布事项，入口只传事项 ID，`agent/session.py` 保存独立会话，`agent/sop/generation.py` 产出 `GuideSpec` 并复用问答引擎。详见 [问答维护说明](campus-guide/docs/qa.md) 与 `campus-guide/docs/guide.md`。

维护问答时运行 `tests/test_qa_units.py`、`tests/test_qa_engine.py`、`tests/test_ask_stream_http.py`、`tests/test_chat_ui.py` 及完整测试。检索与问答对照入口为 `python -m eval.run_comparison`（`search` 与 `qa` 两种模式），结果独立写入 `eval/results/comparison/`。真实评测会调用配置的模型服务。

### 知识入库

`agent/knowledge/` 编排草稿入库、持久任务、版本发布和索引切换。`kb/structure.py` 和 `kb/structured_chunks.py` 保存结构与原文定位。`kb/versions.py` 管理版本状态，SQLite 保存原件登记、知识块和任务。本地 Chroma 与 BM25 从 SQLite 的处理版本构建。管理员通过 `/api/admin/kb` 管理入库和索引。批量发布经 `agent/knowledge/publication.py` 冻结范围并复用逐份发布任务，不能绕开元数据和版本检查。维护步骤见 `campus-guide/docs/knowledge.md`。

`kb/metadata/` 从结构块提取标题、部门、发布日期和有效期。网页头别名和已核实的官网来源映射集中在 `headers.py`。首次解析填充空缺，待发布稿重新解析仅更新未确认且仍与上次建议一致的自动值，重新切块复用来源记录。规则变更时检查 `storage.RULE_VERSION`。发布日期占位、上传日及冲突调整值只用于管理，公开文档、检索、问答和通知通过 `PUBLIC_EFFECTIVE_DATE` 统一过滤。修改相关逻辑时运行 `tests/test_knowledge_headers.py`、`tests/test_knowledge_metadata.py`、`tests/test_knowledge_ui.py` 及完整测试。

校园内容在 `kb/campus.py` 中独立使用 SQLite 持久化，不进入 RAG 检索。

## 依赖和运行配置

- Web/API：FastAPI、Uvicorn、Pydantic、python-multipart、httpx、python-dotenv。
- 知识与检索：Chroma、rank-bm25、jieba、PyMuPDF、python-docx。
- 前端与测试：Streamlit、pytest。
- 模型使用 DeepSeek 兼容聊天接口。缺少密钥时问答返回 `unavailable` 并提示切换资料检索。
- 默认嵌入：512 维字符 bigram 哈希；默认重排：词面 token 覆盖与短语匹配。二者均不是语义模型。
- 可选嵌入：`EMBEDDING_PROVIDER=bge` 使用本地 Sentence Transformers 模型。模型切换后必须全量重建向量索引，避免查询向量与已有索引维度或语义空间不匹配。
- Chroma 通过嵌入式持久化客户端运行，无需单独服务。
- `config.py` 是配置读取入口。新增配置应在该文件添加读取函数，并在 `.env.example` 说明。相对路径按项目根目录使用。
- `.env`、原始资料、向量库、派生知识块、运行时数据库、日志和评测结果均为本地或生成数据，不得提交密钥或用户上传资料。

## 接口、数据与兼容性

- 知识库管理统一使用 `/api/admin/kb`。当前接口契约见 `campus-guide/docs/api.md`。修改请求/响应字段时同步更新模型、接口文档和对应测试。
- 新增或移除路由时同步更新路由注册测试和接口文档。
- `agent/api/__init__.py` 保留拆分前的部分顶层名称供旧测试或脚本兼容。重构接口层时先检查这些导出和调用者。
- 流式问答每个 `delta` 携带已核验句子及出处。收到 `final` 时以最终响应为准，取消或断开时保留已收到的核验内容。
- `agent/api/smart_runtime.py` 持有异步 HTTP 池和受控检索线程池，模型请求与向导生成共用并发额度。`agent/api/ask_sessions.py` 在单进程跟踪流式取消。`web/chat_stream.py` 管理后台网络任务，界面状态由 Streamlit 脚本线程更新。
- 嵌入模型的变更要求全量重建向量索引。修改知识块字段时，应检查建库、BM25、Chroma 元数据、引用、API 和评测链路。
- 管理员 token 与办事会话目前存于进程内存。单进程演示可用，多进程部署前需替换为共享存储。
- 知识库按单个 Uvicorn 工作进程运行。同一库由 SQLite 所有权锁保护。索引准备成功后再提交发布状态，历史引用通过旧块 ID 追溯。
- `eval/run_eval.py` 只能经 HTTP 访问后端，评测题与判定规则基于示例材料，不应将基线分数视为正式校园资料上的质量结论。

## 业务边界和既有约定

- 回答只依据检索到的校园材料，不以模型常识补齐制度事实；依据不足时优先拒答或澄清。
- 向导默认空目录。测试事项仅在隔离夹具中注入。禁止将办理条件写入日志或数据库。校园样例内容必须标示为示例或草稿。缺少正式资料的地点、电话、标准不得自行补全。
- 天气工具已接入 Open-Meteo；校历、电话和空教室工具当前没有确认数据源，接口返回 501。
- 首版不做 OCR，不对接教务系统，不查询个人成绩或代选课程。
- 文档、注释及用户可见文案使用中文。技术标识、协议名、库名、API 字段和代码符号保留原文。
- 新业务逻辑放入所属模块，避免把实现堆入路由文件。新增 API 应复用 Pydantic 模型和对应 router。
- 保持现有调用方行为，避免无关重排和格式改动。为每项改动运行相关测试；涉及 API 或共享数据结构时运行完整测试集。
