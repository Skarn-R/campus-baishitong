# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project context

“校园百事通”是一个面向桂电南宁研究院师生的 RAG 校园事务智能体，参加“弘毅杯”AI 创新实践大赛。仓库里有两套实现，先分清再动手：

- `campus-guide/` — **当前开发目标**：FastAPI + Streamlit + Chroma 的 RAG 应用。检索问答、管理员认证与知识库管理、办事向导、天气工具、反馈、通知、日志管理与评测链路已实现；校历/电话/空教室工具因数据源待确认仍返回 501。办事事项与评测题基于示例资料，需标注为草稿/基线。
- `app/` — **可运行的旧版 MVP**：零第三方依赖的 Python 标准库 HTTP 服务，BM25 + 字面 TF-IDF 双路召回、DeepSeek 可选、原生 HTML 界面。用它作为行为参考和演示兜底，不要把它当作新架构继续扩展。
- `prototype/index.html` — 静态设计稿，只能点击切页，没有后端。
- `_work/` — 生成需求文档与示意图的脚本，不属于运行时。

赛程参考：报名截止 2026-12-08，作品提交 2026-12-09 至 12-15，线下答辩在 12 月下旬（以赛事通知为准）。

## Commands

### 环境（campus-guide）

系统默认 `python` 是 3.14，部分依赖没有轮子。统一使用 Python 3.11 的项目虚拟环境：

```bat
cd campus-guide
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

只验证骨架时可只装轻量依赖：

```bat
pip install fastapi uvicorn pydantic python-multipart pyyaml httpx pytest
```

macOS / Linux 把 `.venv\Scripts\` 换成 `.venv/bin/` 即可。

### 构建知识库

```bat
cd campus-guide
.venv\Scripts\python.exe -m kb.build_all --raw-dir data/raw --mode full
```

### 后端

```bat
cd campus-guide
.venv\Scripts\python.exe -m uvicorn agent.api:app --reload --port 8000
```

- Swagger：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>

### 前端

```bat
cd campus-guide
.venv\Scripts\python.exe -m streamlit run web/app.py
```

默认 <http://127.0.0.1:8501>，主题在 `.streamlit/config.toml`，通过 `API_BASE_URL` 连接后端。

### 测试

```bat
cd campus-guide
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest tests/test_smoke.py -q
.venv\Scripts\python.exe -m pytest tests/test_smoke.py::test_health_returns_200 -q
.venv\Scripts\python.exe -m compileall -q .
```

`pyproject.toml` 已设置 `testpaths = ["tests"]` 与 `pythonpath = ["."]`，测试需从 `campus-guide/` 运行。

### 命令行

```bat
cd campus-guide
.venv\Scripts\python.exe -m kb.build_all --help
.venv\Scripts\python.exe -m eval.run_eval --help
```

完整建库命令见上文；评测前需先启动后端，运行方式见 `campus-guide/README.md`。

### 旧版 MVP

```bat
cd app
python server.py
```

或双击 `app\run.bat`。可选：`pip install pymupdf` 以解析 PDF；在 `app/.env` 写 `DEEPSEEK_API_KEY` 接入模型，不配也能以抽取式回答运行。

## Architecture

### campus-guide（当前目标）

分层与依赖方向（禁止反向依赖）：

```text
web/app.py
    │ HTTP
    ▼
agent/api/            ← 接口层（按业务域拆分的 router 包）
    │
    ▼
agent/router.py · agent/generate.py · agent/sop/engine.py · agent/tools/
    │
    ▼
retrieval/service.py
    │
    ▼
retrieval/hybrid.py · retrieval/rerank.py · retrieval/cite.py · retrieval/store.py
    │
    ▼
kb/parse.py · kb/clean.py · kb/chunk.py
```

- `eval/run_eval.py` 只允许通过 HTTP 调 `/api/ask`，不得 import 业务模块。完整评测需确认后端、知识库与模型可用；限量或连接失败的报告仅作诊断，不可当作性能结论。
- `web/` 只通过 HTTP 访问后端。

关键约定：

- `agent/api/` 是接口契约的唯一来源：`models.py` 定义全部 Pydantic 请求/响应模型，`routers/` 下按业务域拆分 11 个模块（ops / search / ask / sop / tools / kb / notices / campus / auth / logs / eval），`common.py` 放运行时状态与入库任务，`security.py` 放认证，`ask_flow.py` 放问答流程编排；改动字段必须同步 `docs/api.md`。当前 27 个唯一路径 / 31 个操作，`tests/test_api_routers.py` 会锁定这一数量。
- `campus-guide/config.py` 是配置的唯一入口：导入时加载 `.env`，读取函数在调用时读 `os.environ`（便于测试 monkeypatch）。`TOP_K`、`RECALL_N`、`RRF_K`、`REFUSE_SCORE`、`LLM_TEMPERATURE`、路径与日志级别都从这里取，不要在各模块直接 `os.environ.get`；前端也通过 `config.api_base_url()` 取后端地址。
- 27 个唯一路径 / 31 个操作（健康检查、问答检索、管理认证、知识库管理、办事向导、工具、通知、反馈、评测汇总与日志管理）；`/api/feedback` 已实现，`/api/tools/weather` 接入 Open-Meteo，`calendar`/`contact`/`classroom` 因数据源待确认仍返回 501。
- `kb/chunk.py` 定义 13 字段 `ChunkMetadata`，是知识库、检索、引用、评测共用的数据结构。
- `retrieval/store.py` 是 Chroma 的唯一入口：加载 `campus-guide/.env`、创建 `PersistentClient`、关闭匿名遥测，默认目录 `data/chroma`。Chroma 为嵌入式使用，不需要单独启动服务。
- `retrieval/embed.py` 默认使用 `LocalHashEmbedder`（字符 bigram 哈希到 512 维），也支持 `EMBEDDING_PROVIDER=bge` 使用本地 sentence-transformers 模型；`retrieval/rerank.py` 使用 `LocalOverlapReranker` 词面打分，不是语义 cross-encoder。切换嵌入模型后须全量重建向量索引。
- 管理认证：`.env` 支持 `ADMIN_PASSWORD` 明文兼容值与登录时优先使用的 scrypt `ADMIN_PASSWORD_HASH`；`POST /api/admin/login` 签发内存 token（默认 8 小时）。当前受保护接口要求 `ADMIN_PASSWORD` 或 `ADMIN_PASSWORD_HASH` 至少配置一个，可仅配置哈希部署。问答每 IP 令牌桶为 20 次/分钟；登录同 IP 失败 10 次锁定 15 分钟，均为代码固定值。
- 知识库管理：上传要求 `dept` 与 `effective_date`，后台线程异步入库；同标题且新日期更晚时旧版标记“已被替代”；禁用只标记“已失效”并从检索排除，不物理删除。
- `web/app.py`：对话、办事向导、校园速查、校园生活、管理后台。后台需登录，包含概览、知识库管理、通知管理、校园内容管理、入库任务、评测看板和日志管理。
- 校园内容：`GET /api/campus/{section}` 公开读取 `quick`（校园速查）或 `life`（校园生活）；`PUT /api/admin/campus/{section}` 需管理令牌与 `revision`，整栏更新，版本过期返回 409。`kb/campus.py` 使用 SQLite，`CAMPUS_DB_PATH` 默认 `data/campus.sqlite3`，与问答检索独立。
- 流式问答：`/api/ask` 传 `stream=true` 返回 SSE（`meta → delta* → citations? → final`，出错为 `error`）。仅在有通过校验的引用时发送一次 `citations`，最终回答与引用以 `final` 为准，不能用检索候选回填空引用；模型只输出带 `[n]` 的纯文本，置信度由 `agent/api/ask_flow.py` 的 `grade()` 按引用校验计算；`stream=false` 保持完整 JSON，评测使用。前端 `web/app.py` 用单一固定占位符逐步 `st.empty().text()`，避免 `st.write_stream` 动态 Markdown 子树造成 React `removeChild` 错误。
- 办事向导：`agent/sop/matters/*.yaml` 当前基于旧版 `app/data/matters.json` 示例，必须向用户标注“草稿、非正式规定”；缺少正式资料的地点、电话、标准不得猜。接口 `/api/matters`、`/api/sop/start`、`/api/sop/{session_id}/step`、`/api/sop/{session_id}/cancel`；会话以内存保存，支持逐槽追问、上一步、重来、取消/换话题。
- 工具与反馈：`GET /api/tools/weather?city=...` 用 Open-Meteo 当天预报，网络错误结构化降级；城市必填、不默认为校区。calendar/contact/classroom 数据源未确认，仍 501。`/api/feedback` 写入 `data/feedback.jsonl`（忽略），同 msg_id 覆盖最新，不采集身份/IP。
- 通知：`kb/notices.py` 存 `data/notices.json`（已忽略）；`kb/manage.py` 在入库/替代/禁用时调用 `add_auto_notice`；接口 `GET /api/notices`（公开）与 `/api/admin/notices`（增删改，需令牌）。
- 一次 `/api/ask` 的目标链路：意图路由（qa/procedure/chitchat/invalid）→ 检索 → 生成 → 逐句引用校验 → 三档置信度/拒答 → 结构化回答卡片。
- 评测用消融：`/api/ask` 可选 `ablation`（vector_only / bm25_only / no_rrf / no_rerank / no_cite / no_retrieval），默认 null 行为不变；检索模式在 `retrieval/hybrid.py` 的 `SEARCH_MODES`，`score` 始终是重排分数（用于拒答阈值），但只有默认模式用它排序。评测结果及口径见 `campus-guide/eval/report.md`；当知识块非空而 Chroma 集合为空时，应全量重建向量索引并重启后端后再评测。最近跨文档实现按明确的协调连接词拆分子问题，分别检索后合并有依据的结果；`ask_retrieval_timing` 与 `ask_phase_timing` 只记录阶段耗时及计数，不记录问题原文。
- 日志：`agent/logging_setup.py` 统一配置。控制台输出可读文本；文件按日写入 `logs/app-YYYY-MM-DD.log`（JSON Lines），**文件为惰性创建——启动时不预建，第一条日志写入时才生成**；保留 `LOG_RETENTION_DAYS`（默认 14）天自动清理；`LOG_DIR`/`LOG_LEVEL` 由 `.env` 控制。访问日志中间件在 `agent/api/__init__.py`，不含问题原文与 IP；检索不足、模型失败、天气降级、向量库不可用各写 warn。管理端接口 `/api/admin/logs`（列表/内容/删除/清空）需 `X-Admin-Token`，后台“日志管理”消费这些接口；访问日志中间件跳过 `/api/admin/logs*`，避免删除日志的请求把文件重建。
- 评测：`data/eval/questions.csv`（30 题基线，列为 question_id/question/answer/source_doc_id/source_page/question_type/allow_refuse/difficulty/matter_id）；`eval/run_eval.py` 只走 HTTP，支持 `--mode compare|ablation`、`--limit`、`--only-mode`；产物在 `eval/results/`（忽略），并自动生成 `eval/report.md`。`GET /api/eval/summary` 读取 `eval/results/summary.json`，缺失时 `available=false`。
- 数据流：`data/raw` → 解析（保留页码）→ 清洗 → 切块（400—600 字、重叠 80 字）→ Chroma + BM25 → 检索 → 编排。

### app/（旧版 MVP）

- `server.py`：标准库 `ThreadingHTTPServer`，提供 `/api/ask`、`/api/ingest`、`/api/upload`、`/api/docs`、`/api/stats`、`/api/matters` 与静态页面。
- `core/ingest.py` 解析 txt/md/docx/pdf 并切块；`core/index.py` 实现 BM25 + TF-IDF + RRF；`core/answer.py` 做拒答阈值、材料组装与引用校验；`core/llm.py` 调用 DeepSeek。
- `data/matters.json` 是办事事项配置；`prompts/system.txt` 是回答铁律；`web/` 是原生 HTML/JS 界面。
- 没有第三方依赖，适合答辩现场兜底；但它不是 `campus-guide/` 的实现基础。

## Repository conventions

- 用户可见文案、文档、注释统一使用中文。
- 最小闭环已实现；新增功能按模块实现，未实现的函数保留 `TODO: 待实现` + `raise NotImplementedError`，对应接口返回 501。
- 已确认（2026-12-06）：会话用内存字典；管理认证用 `.env` 口令 + `X-Admin-Token`；评测集增加 `difficulty`/`matter_id`；评测看板走 `/api/eval/summary`；原始资料不入库；只接 DeepSeek；首版不做 OCR；使用 Python 3.11 虚拟环境运行。未确定事项先看 `campus-guide/TODO.md`，不要自行臆测。
- `campus-guide/.env`、`.venv`、`data/chroma`、`data/raw` 内容、`data/chunks.jsonl`、`data/docs.json` 均被忽略，不要提交。仓库中只保留 `.env.example`。
- 前端只通过 HTTP 使用真实后端，不允许跳过管理认证。校园内容示例在 `kb/campus_samples.json`，必须保留示例标识，不得当作正式资料。
- 示例文档可复制到 `campus-guide/data/raw` 做本地验证，但该目录被忽略、不得提交；正式资料仍需替换。
- Chroma 客户端版本以 `chromadb.__version__` 为准（当前 1.5.9）；`chroma --version` 显示的 1.4.4 是自带服务端组件版本。
- 解析与检索依赖（PyMuPDF、rank-bm25、python-docx、jieba）已安装到 `.venv`；重建环境时执行 `pip install -r requirements.txt`。
