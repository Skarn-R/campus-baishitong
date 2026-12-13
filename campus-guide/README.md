# 校园百事通 · campus-guide

基于 RAG 的校园智能向导 Agent，面向桂电南宁研究院师生。

**项目总览、功能模块与接口介绍见仓库根目录的 [README.md](../README.md)。** 本文件只讲本子项目的安装、启动、配置与评测复现。

技术栈：Python 3.11 + FastAPI + Chroma + BM25，前端 Streamlit，模型 DeepSeek（无 Key 时降级为抽取式回答）。

---

## 1. 环境

系统默认 `python` 是 3.14，部分依赖没有轮子；统一使用 Python 3.11 虚拟环境。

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

macOS / Linux 把 `.venv\Scripts\` 换成 `.venv/bin/`。

可选依赖：语义嵌入（`EMBEDDING_PROVIDER=bge` 时需要，默认 `hash` 不需要）：

```bash
pip install sentence-transformers>=3.0
```

首次使用 bge 需联网下载约 100 MB 权重，之后完全离线。

---

## 2. 构建知识库

```bat
REM 示例文档跑通（data/raw 已被 .gitignore 忽略，不会提交）
copy ..\app\data\raw\*.txt data\raw\
.venv\Scripts\python.exe -m kb.build_all --raw-dir data\raw --mode full
```

流程：解析 → 清洗 → 切块 → 写 `data/chunks.jsonl` 与 `data/docs.json` → 建 Chroma 集合。

---

## 3. 启动

```bat
REM 后端
.venv\Scripts\python.exe -m uvicorn agent.api:app --reload --port 8000

REM 前端（另开窗口）
.venv\Scripts\python.exe -m streamlit run web/app.py
```

- 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>
- 前端默认：<http://127.0.0.1:8501>

也可以 `python -m agent.api` 启动后端，监听地址取自 `.env` 的 `API_HOST` / `API_PORT`。

Windows 服务管理：双击 `manage.bat` 可选择启动 / 停止 / 检查状态；也可直接用 `start_all.bat`、`stop_all.bat`、`check_ports.bat`。批处理文件使用 GBK/ANSI 编码以适配中文 Windows，编辑时请保持该编码。

---

## 4. 配置

全部配置集中在 `config.py`，值来自 `.env`（导入时加载，读取时读环境变量，便于测试 monkeypatch）。前端也通过 `config.api_base_url()` 取后端地址，不在别处重复解析环境变量。

常用键：

| 键 | 默认值 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 空 | 留空即无 Key 运行，自动走抽取式回答 |
| `LLM_MODEL` | `deepseek-chat` | 模型名 |
| `LLM_TEMPERATURE` | `0.2` | 采样温度 |
| `EMBEDDING_PROVIDER` | `hash` | `hash` 或 `bge`；切换后须全量重建索引 |
| `RECALL_N` / `TOP_K` / `RRF_K` | 20 / 5 / 60 | 召回条数、返回条数、RRF 参数 |
| `REFUSE_SCORE` | `0.15` | 低于该分数判定无依据 |
| `ADMIN_PASSWORD` / `ADMIN_PASSWORD_HASH` | 空 | 至少配一个；哈希优先，公网建议只配哈希 |
| `LOG_LEVEL` / `LOG_DIR` / `LOG_RETENTION_DAYS` | INFO / logs / 14 | 日志级别、目录与保留天数 |
| `CAMPUS_DB_PATH` | `data/campus.sqlite3` | 校园速查和校园生活的 SQLite 文件，首次访问各栏目时从 `kb/campus_samples.json` 初始化 |
| `LLM_MAX_CONCURRENCY` / `LLM_QUEUE_TIMEOUT` | 4 / 5 | 单进程同时访问模型的上限、每次排队等待秒数 |
| `LLM_TIMEOUT` | 60 | 每次模型调用的时间预算（秒），含排队与退避 |
| `LLM_MAX_RETRIES` / `LLM_RETRY_BACKOFF` | 2 / 1 | 首字输出前遇上游 429 的额外重试次数、指数退避基数（秒），同时遵循 Retry-After |
| `API_BASE_URL` | `http://127.0.0.1:8000` | 前端连接的后端地址 |

安全阈值是代码固定值，不通过环境变量调整：问答每 IP 令牌桶 20 次/分钟；管理员登录同 IP 失败 10 次锁定 15 分钟。

---

## 5. 前端

- 主界面：对话 / 办事向导 / 校园速查 / 校园生活 / 管理后台。所有页面通过 HTTP 访问后端，进入后台需登录。
- 对话先流式显示正文；仅在存在通过校验的引用时发送一次 `citations`。最终正文、出处与置信度以 `final` 为准。
- 校园速查与校园生活：点击分类查看详情，也可按分类名称、简介、条目标题、地点或内容搜索。标有“示例”的信息仅供参考。
- 后台：概览 / 知识库管理 / 通知管理 / 校园内容管理 / 入库任务 / 评测看板 / 日志管理。进入「校园内容管理」后，选择栏目即可维护分类和条目、标记示例；删除需确认，遇到版本冲突请重新加载后再编辑。
- 主题在 `.streamlit/config.toml`（主色 `#1F4E79`），已关闭 Streamlit 使用统计。

---

## 6. 验证与测试

```bat
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m compileall -q .
```

`pyproject.toml` 已设置 `testpaths = ["tests"]` 与 `pythonpath = ["."]`，测试须在 `campus-guide/` 下运行。

`tests/test_api_routers.py` 会校验：各业务域 router 都已注册、都有分组标签、接口总量为 27 个唯一路径 / 31 个操作。拆分或新增接口后必须让它保持通过。

---

## 7. 评测

专项回归与原有基线分开运行。`python -m eval.run_special` 通过 HTTP 使用 `eval/special_questions.json`，按同一份回答对照旧规则与分项评分，结果写入 `eval/results/special/` 下的独立目录。该命令会发起模型请求。专项题按主题定位、数字与同义表述匹配、分项引用及文档标题判定，不代替人工语义核查。更换正式资料时需同步调整题目与预期标题。

模型请求在 `llm_timing` 日志中记录等待、退避、首字和总耗时，以及尝试次数与结果。评测脚本的降级重试和客户端的上游 429 重试分别计数。流式正文开始后不再重发请求。

题库在 `data/eval/questions.csv`，当前 30 题（single_hop 10 / cross_doc 6 / procedure 8 / refuse 6），基于 3 篇示例文档，属基线评测。脚本只走 HTTP 调 `/api/ask`，不 import 业务模块。

```bat
REM 冒烟：前 3 题，只跑完整系统
.venv\Scripts\python.exe -m eval.run_eval --limit 3 --only-mode full

REM 正式：全部 7 种模式（约 20–30 分钟）
.venv\Scripts\python.exe -m eval.run_eval --mode all
```

7 种模式 = 完整系统 / 无检索直答 / 无引用要求 + 仅向量 / 仅 BM25 / 关 RRF / 关重排。

每次运行按开始时间写入独立目录 `eval/results/<YYYYMMDD_HHMMSS>/`；管理后台的评测看板可下拉切换历史批次。
`--out` 可显式指定目录，省略时自动按时间分目录。

| 产物 | 内容 |
|---|---|
| `eval/results/<时间>/per_question.csv` | 逐题明细：回答、要点覆盖、出处是否命中、拒答、校验问题数、延迟、是否降级 |
| `eval/results/<时间>/summary.json` | 各组汇总指标，供管理后台评测看板按批次读取 |
| `eval/results/<时间>/run_meta.json` | 运行时间、后端地址、题库哈希、知识库规模、模型 |
| `eval/results/<时间>/report.md` | 本批报告：方法、三组对照、消融、失败案例、结论、口径与限制 |
| `eval/report.md` | 最新一批报告的副本，便于直接打开 |

脚本会检测“大模型失败降级为抽取式”的回答并自动重试（`--retries`，默认 2 次），重试后仍降级的条数写进报告。

**解读前提**：只有完整题集、目标模式均实际跑完，且服务、知识库、模型都可用时，报告才能作为性能结论。限量冒烟、连接失败、模型降级或知识库缺失的报告只能当诊断材料。

出现大量降级时，先查 `.env` 的模型配置与 `logs/app-*.log` 里的 `llm_failed_fallback`、`ask_phase_timing`；当知识块非空而 Chroma 集合为空时，应全量重建向量索引并重启后端后再评测。

---

## 8. Chroma 向量库

- 客户端 `chromadb 1.5.9`，`chroma --version` 显示的 1.4.4 是自带服务端组件版本，嵌入式使用以 `chromadb.__version__` 为准。
- 持久化目录 `data/chroma`（`VECTOR_STORE_DIR`），已被 `.gitignore` 忽略，就是一个可拷贝的文件夹。
- 嵌入式 `PersistentClient`，不需要单独启动服务，构造时关闭匿名遥测。

验证命令：

```bat
.venv\Scripts\python.exe -c "import chromadb; from chromadb.config import Settings; c=chromadb.PersistentClient(path='data/chroma', settings=Settings(anonymized_telemetry=False)); print(chromadb.__version__, c.list_collections())"
```

---

## 9. 目录

```text
campus-guide/
├── kb/           # 知识层：解析、清洗、切块、建库、文档治理、通知与校园内容存储
├── retrieval/    # 检索层：Chroma 客户端、嵌入、双路召回、重排、引用校验
├── agent/        # 编排层：路由、生成、会话、办事状态机、工具
│   └── api/      # 接口包：models / common / security / ask_flow + routers/ 十一个模块
├── web/          # 入口层：Streamlit 主界面和管理后台
├── eval/         # 评测脚本与报告
├── data/         # 原始文件、解析文本、评测集
├── docs/         # 接口契约与架构说明
└── tests/        # 契约、冒烟、路由守卫与单元测试
```
