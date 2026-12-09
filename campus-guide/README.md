# 校园百事通 · 最小闭环

基于 RAG 的校园智能向导 Agent，面向桂电南宁研究院师生。
当前已实现**最小 RAG 闭环**：示例文档建库 → 本地哈希向量 + BM25 双路召回 → RRF → 词面重排 → 抽取式/DeepSeek 生成 → 引用校验 → 前端真实问答。
办事向导、天气工具、反馈与评测已接通；校历/电话/空教室工具仍属于后续范围。

## 当前状态

- `GET /api/health` 返回 `200`。
- 已实现：`/api/search`、`/api/ask`、`/api/docs`、`/api/stats`、`/api/upload`、`/api/ingest`、`/api/admin/login`、`/api/admin/logout`、`/api/admin/tasks`、文档切块预览与禁用。
- 已实现：`/api/matters`、`/api/sop/*`、天气 `/api/tools/weather`（Open-Meteo）、`/api/feedback`；校历、电话、空教室工具因数据源尚未确认仍返回 `501`。
- Streamlit 1.68.0 已安装。主界面三页：对话 / 办事向导 / 管理后台。
- 管理后台为独立侧栏界面，含五个模块：概览 / 知识库管理 / 通知管理 / 入库任务 / 评测看板；可“返回主界面”。
- 空态进入管理后台先显示管理员登录；演示模式直接进入后台。
- 左侧导航下方“最近通知”显示最新 3 条（置顶在前），点击打开详情弹窗，“全部通知”可按分类筛选；演示模式仍显示示例通知。
- 对话为流式输出：先显示找到的出处，再逐字显示回答，结束后补上置信度与出处卡片。
- 左侧提供“演示模式”开关：默认空态调用真实接口；开启后使用本地示例数据。
- 建库命令行与评测命令行均已实现；评测看板读取 `/api/eval/summary`。

## 管理后台

- 登录：在 `campus-guide/.env` 设置 `ADMIN_PASSWORD`；`POST /api/admin/login` 返回 token，默认 8 小时有效，后续请求带 `X-Admin-Token`。
- 知识库管理：上传支持 `.pdf/.docx/.txt/.md`，部门与生效日期必填；上传后创建**异步入库任务**。
- 文档列表：显示部门、页数、块数、生效日期与状态；支持切块预览和“禁用/标记失效”。
- 版本治理：同标题且新文件生效日期更晚时，旧版自动标记为“已被替代”并写 `superseded_by`。
- 增量索引：上传只重建该文档的块与向量；`POST /api/ingest` 提供全量重建。

## 通知

- 来源：管理员在后台“通知管理”手动发布；文档入库、被新版替代、被禁用时自动生成。
- 字段：标题、正文、发布部门、分类（教务/后勤/财务/学工/其他）、置顶、截止日期（过期自动从前台消失）、关联知识库文档、原文链接。
- 管理：发布、编辑、下线/重新上线、置顶、删除。数据存于 `data/notices.json`（不提交 Git）。

## 办事向导

- 从“办事向导”选择差旅费报销、校园卡补办或缓考申请，系统逐项追问，支持“上一步”“重来”“取消/换话题”，完成后展示步骤、材料清单并可导出。
- 事项配置位于 `agent/sop/matters/*.yaml`，现有内容基于旧版 `app/data/matters.json` 示例；页面会醒目标注“示例草稿，非学校正式规定”。正式使用前需用学校有效资料复核。
- 会话状态只在后端内存保存，重启服务后会清空。

## 工具与反馈

- `GET /api/tools/weather?city=南宁`：Open-Meteo 当天预报，按城市时区返回日汇总和逐小时天气，不需要 API Key；网络失败以 `data.available=false` 降级，不伪造数据。城市必须由用户明确提供。
- 校历、电话、空教室接口因数据源尚未确认仍返回 501。
- 每张真实回答卡片有 👍 / 👎；点踩可选填评论。`/api/feedback` 每个 `msg_id` 只保留最新记录，写入本地 `data/feedback.jsonl`，不会收集用户身份/IP，也不会提交 Git。

## 日志

- 控制台：可读文本，格式为 `时间 级别 campus_guide {JSON}`；uvicorn 自带的请求行仍单独输出，不写入文件。
- 文件：`logs/app-YYYY-MM-DD.log`，每天一个，JSON Lines（每行含 `ts`、`level`、`event` 与事件字段），UTF-8。
- 保留：默认 14 天，超过天数自动删除；由 `LOG_DIR`、`LOG_RETENTION_DAYS`、`LOG_LEVEL` 控制。
- 内容：请求摘要（方法、路径、状态码、耗时、请求 ID）、检索不足、模型降级、天气不可用、向量库不可用等；不记录问题原文、IP 或口令。
- 管理：后台“日志管理”可看目录占用与文件列表、按日期查看最近 N 行、按级别/事件/关键词筛选、删除单日文件或清空全部。
- 日志管理接口自身（`/api/admin/logs*`）不写访问日志，避免清空后立刻又被“删日志的请求”重建。
- 目录已被 `.gitignore` 忽略；Docker 部署时通过 `./logs:/app/logs` 挂载持久化。

## 环境要求

- Python 3.11（与需求文档和 Docker 镜像一致）。
- 本机已安装 Python 3.11.9，并已用它创建 `campus-guide/.venv`。
- 系统默认的 `python` 是 3.14，直接用它建虚拟环境会缺少部分依赖轮子；请用 `py -3.11` 建环境。
- Chroma 已安装并验证：`chromadb 1.5.9`。

## 安装

```bash
cd campus-guide
py -3.11 -m venv .venv
```

Windows：

```bat
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

macOS / Linux：

```bash
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

只验证骨架启动时，可以只装轻量依赖：

```bash
pip install fastapi uvicorn pydantic python-multipart pyyaml httpx pytest
```

**可选依赖**：语义嵌入（`EMBEDDING_PROVIDER=bge` 时需要，默认 `hash` 模式不需要）：
```bash
pip install sentence-transformers>=3.0
```
首次使用 bge 模式需联网下载约 100MB 模型权重，之后完全离线可用。

## 构建知识库

先用示例文档跑通（`data/raw/` 已被 `.gitignore` 忽略，不会提交）：

```bat
copy ..\app\data\raw\*.txt data\raw\
.venv\Scripts\python.exe -m kb.build_all --raw-dir data/raw --mode full
```

建库会完成解析 → 清洗 → 切块 → 写 `data/chunks.jsonl` 与 `data/docs.json` → 建 Chroma 集合。

## 启动后端

服务管理（Windows）：双击 `manage.bat`，可按键选择启动 / 停止 / 检查服务状态；也可以直接双击 `start_all.bat`、`stop_all.bat`、`check_ports.bat`。启动时会打开后端与前端窗口并自动打开前端页面；停止时结束 8000/8501 上的监听进程；检查脚本会同时检查端口监听与 `/api/health`、`/_stcore/health`。批处理文件使用 GBK/ANSI 编码以适配中文 Windows，编辑时请保持该编码。

也可以手动启动：

```bash
uvicorn agent.api:app --reload --port 8000
```

也可以用 `python -m agent.api` 启动，此时监听地址取自 `.env` 的 `API_HOST` / `API_PORT`。

- 接口文档：<http://127.0.0.1:8000/docs>
- 健康检查：<http://127.0.0.1:8000/api/health>

## 启动前端

```bash
streamlit run web/app.py
```

- 默认地址：<http://127.0.0.1:8501>
- 主题配置在 `.streamlit/config.toml`：主色 `#1F4E79`、背景 `#F4F6F9`、卡片背景 `#FFFFFF`。
- 已关闭 Streamlit 匿名使用统计：`browser.gatherUsageStats = false`。
- 前端通过 `API_BASE_URL` 环境变量连接后端，默认 `http://127.0.0.1:8000`。

### 演示模式

- 默认关闭：页面显示空态，并调用真实 `/api/*`；知识库为空时返回拒答或空列表。
- 打开左侧「演示模式」后：使用 `web/demo_data.py` 中的示例回答、事项、通知、文档与指标。
- 演示模式会跳过管理员登录门禁，直接查看管理后台五个模块。
- 演示数据只用于界面验收和答辩演示，不代表真实后端数据。

## 验证

```bash
pytest
python -m kb.build_all --help
python -m eval.run_eval --help
```

预期：

- 测试全部通过；
- 建库命令可直接执行（先放入 `data/raw/` 文件）；
- 评测命令完成一次完整评测（约 10 分钟，取决于模型速度）。

已验证（2026-12-06）：`compileall` 通过；18 个 pytest 通过；示例文档 3 篇 / 16 块建库成功（Chroma + BM25）；`/api/ask` 对有效问题返回 `high` 与 5 条出处，对“学校游泳馆几点开门”返回 `low` 与 0 条出处；管理员登录、异步上传、版本替代、切块预览与禁用流程实测通过；前后端启动后健康检查分别为 200 / ok。

## Docker

```bash
docker compose up --build
```

**重要**：当前只启动后端服务；前端按上面的 `streamlit run` 单独启动。

**首次运行注意**：容器内 `data/` 目录为空（`.dockerignore` 排除），需挂载本地知识库：
```yaml
# docker-compose.yml 添加
volumes:
  - ./data:/app/data:ro  # 只读挂载，避免容器修改本地数据
```
或先在容器内构建知识库（需挂载 `data/raw`）。

## Chroma 向量库

- 客户端：`chromadb 1.5.9`，已安装到 `campus-guide/.venv`。
- 持久化目录：`data/chroma`，由 `.env` 的 `VECTOR_STORE_DIR` 指定，已被 `.gitignore` 忽略。
- 使用嵌入式 `PersistentClient`，不需要单独启动 Chroma 服务；向量库就是一个可拷贝的文件夹。
- 构造客户端时关闭匿名遥测：

```python
from chromadb.config import Settings

settings = Settings(anonymized_telemetry=False)
```

- 验证命令：

```bat
.venv\Scripts\python.exe -c "import chromadb; from chromadb.config import Settings; c=chromadb.PersistentClient(path='data/chroma', settings=Settings(anonymized_telemetry=False)); print(chromadb.__version__, c.list_collections())"
```

说明：`chroma --version` 显示的是 Chroma 自带服务端组件版本（1.4.4），与 Python 客户端版本 1.5.9 不同；嵌入式使用以 `chromadb.__version__` 为准。

当前向量一路使用 `retrieval/embed.py` 的 `LocalHashEmbedder`：字符 bigram 经 CRC32 哈希到 512 维并做 L2 归一化，无需 Key；重排使用 `LocalOverlapReranker` 的词面重合打分。二者是可运行基线，不是语义模型，后续可替换为 bge 或云 API。

## 评测

评测集在 `data/eval/questions.csv`，当前 30 题（基于 3 篇示例文档，属基线评测）。
脚本只通过 HTTP 调 `/api/ask`，不 import 业务模块。

```bat
REM 1. 启动后端（另开窗口）
.venv\Scripts\python.exe -m uvicorn agent.api:app --host 127.0.0.1 --port 8000

REM 2. 冒烟：只跑前 3 题、只跑完整系统
.venv\Scripts\python.exe -m eval.run_eval --limit 3 --only-mode full

REM 3. 正式跑：一次跑完全部对照与消融（约 20–30 分钟）
.venv\Scripts\python.exe -m eval.run_eval --mode all

REM 也可以分开跑
.venv\Scripts\python.exe -m eval.run_eval --mode compare
.venv\Scripts\python.exe -m eval.run_eval --mode ablation
```

脚本会检测“大模型失败降级为抽取式”的回答并自动重试（`--retries`，默认 2 次），
重试后仍降级的条数会写进报告；若该数不为 0，说明本次指标偏低，建议检查网络或额度后重跑。

输出：

| 文件 | 内容 |
|---|---|
| `eval/results/per_question.csv` | 逐题明细：回答、覆盖率、出处是否命中、拒答、校验问题数、延迟 |
| `eval/results/summary.json` | 各组汇总指标，供管理后台“评测看板”读取 |
| `eval/results/run_meta.json` | 运行时间、后端地址、题库哈希、知识库规模、模型 |
| `eval/report.md` | 自动生成的评测报告（方法、对照、消融、失败案例、结论） |

`eval/results/` 已被 `.gitignore` 忽略；`eval/report.md` 会随仓库提交，便于评审查看。
指标为纯规则判定：出处命中看引用 `doc_id`；答案正确看标准答案分词覆盖率 ≥ 0.6；
拒答正确要求回答包含约定的拒答话术。30 题 × 多组约需 10 分钟，取决于模型速度。

## 目录

```text
campus-guide/
├── kb/           # 知识层：解析、清洗、切块、建库
├── retrieval/    # 检索层：Chroma 客户端、嵌入、双路召回、重排、引用校验
├── agent/        # 编排层：路由、生成、会话、办事状态机、工具、API
├── web/          # 入口层：Streamlit 主界面、管理后台与演示数据
├── eval/         # 评测脚本与报告
├── data/         # 原始文件、解析文本、评测集
├── docs/         # 接口契约与架构说明
└── tests/        # 骨架冒烟与契约测试
```

## 接口

完整字段见 [docs/api.md](docs/api.md)，分层与依赖方向见 [docs/architecture.md](docs/architecture.md)。

## 待办

未确认项与模块实现顺序见 [TODO.md](TODO.md)。
