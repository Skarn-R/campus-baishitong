# 校园百事通 · 骨架

基于 RAG 的校园智能向导 Agent，面向桂电南宁研究院师生。
本仓库当前是**可启动的代码骨架**，不包含业务实现。

## 当前状态

- `GET /api/health` 返回 `200`。
- 其余 9 个业务接口返回 `501 Not Implemented`。
- Streamlit 1.68.0 已安装，四个占位页面可启动（健康检查 `/_stcore/health` 返回 `ok`）。
- 建库与评测命令行可以显示帮助，执行时提示尚未实现。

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

## 启动后端

```bash
uvicorn agent.api:app --reload --port 8000
```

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

## 验证骨架

```bash
pytest
python -m kb.build_all --help
python -m eval.run_eval --help
```

预期：

- 测试全部通过；
- 两个命令行都能显示帮助；
- 直接执行建库或评测命令时输出 `TODO: ... 尚未实现` 并返回退出码 2。

已验证（2026-12-05）：`compileall` 通过；13 个测试通过；`uvicorn` 启动后 `/api/health` 返回 200，`/api/search`、`/api/stats` 返回 501；Chroma 持久化读写查询通过；Streamlit `/_stcore/health` 返回 `ok`。

## Docker

```bash
docker compose up --build
```

当前只启动后端服务；前端按上面的 `streamlit run` 单独启动。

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

## 目录

```text
campus-guide/
├── kb/           # 知识层：解析、清洗、切块、建库
├── retrieval/    # 检索层：Chroma 客户端、嵌入、双路召回、重排、引用校验
├── agent/        # 编排层：路由、生成、会话、办事状态机、工具、API
├── web/          # 入口层：Streamlit 四页界面
├── eval/         # 评测脚本与报告
├── data/         # 原始文件、解析文本、评测集
├── docs/         # 接口契约与架构说明
└── tests/        # 骨架冒烟与契约测试
```

## 接口

完整字段见 [docs/api.md](docs/api.md)，分层与依赖方向见 [docs/architecture.md](docs/architecture.md)。

## 待办

未确认项与模块实现顺序见 [TODO.md](TODO.md)。
