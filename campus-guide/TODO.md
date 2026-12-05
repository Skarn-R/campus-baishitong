# TODO

## 已确认决策

- [x] 新建 `campus-guide/`，不改动现有 `app/`
- [x] 后端 FastAPI + uvicorn
- [x] 前端 Streamlit
- [x] 嵌入/重排先接云 API，保留本地适配器接口
- [x] 向量库 Chroma + BM25
- [x] 办事事项配置用 YAML
- [x] 骨架暴露 10 个接口
- [x] 目录按技术层划分
- [x] Docker Compose 只起后端

## 待确认（不阻塞骨架）

8. `TODO(待确认)` 会话状态存哪里：内存 / JSON 文件 / SQLite。
   - 影响：`agent/session.py`、多进程部署、办事向导多轮。
9. `TODO(待确认)` 管理员认证方式：`.env` 口令 + Header，还是 OAuth2/JWT。
   - 影响：`/api/admin/login`、`/api/upload`、`/api/ingest`。
10. `TODO(待确认)` 评测集是否增加 `difficulty`、`matter_id` 等列。
    - 影响：`data/eval/README.md`、`eval/run_eval.py`、评测看板。
11. `TODO(待确认)` 评测看板数据来源：复用 `/api/stats` 还是新增 `/api/eval/summary`。
    - 影响：接口契约与看板实现。
12. `TODO(待确认)` 大文件是否提交 Git / 是否使用 Git LFS。
    - 影响：`.gitignore`、仓库大小、评审克隆。
13. `TODO(待确认)` 是否接入第二家大模型供应商作为兜底。
    - 影响：`agent/llm.py`。
14. `TODO(待确认)` 拍照 OCR 是否进入首版，是否保留 `/api/ocr`。
    - 影响：入口层与接口数量。
15. `TODO(待确认)` Docker Compose 是否需要同时起 Streamlit 服务。
    - 影响：`docker-compose.yml`。

## 实现清单

### 知识层

- [ ] `kb/parse.py`：PDF/Word/txt 解析，保留页码与表格
- [ ] `kb/clean.py`：页眉页脚、水印、全半角、断行处理
- [ ] `kb/chunk.py`：标题层级切块、13 字段元数据、稳定 ID
- [ ] `kb/build_all.py`：解析 → 清洗 → 切块 → 建索引
- [ ] 向量库与 BM25 索引落盘

### 检索层

- [x] Chroma 安装与持久化读写验证（`chromadb 1.5.9`，`data/chroma`）
- [x] `retrieval/store.py`：Chroma 客户端工厂（关闭匿名遥测）
- [ ] `retrieval/embed.py`：云 API 与本地 bge-m3
- [ ] `retrieval/hybrid.py`：双路召回、RRF 融合
- [ ] `retrieval/rerank.py`：云 API 与本地 bge-reranker
- [ ] `retrieval/cite.py`：逐句引用校验
- [ ] `retrieval/service.py`：检索门面

### 编排层

- [ ] `agent/llm.py`：DeepSeek 客户端
- [ ] `agent/router.py`：四类意图路由
- [ ] `agent/generate.py`：严格材料约束的生成
- [ ] `agent/session.py`：会话存储实现
- [ ] `agent/sop/engine.py`：槽位状态机
- [ ] `agent/sop/matters/*.yaml`：差旅报销、校园卡补办、缓考
- [ ] `agent/tools/`：天气、校历、电话、空教室
- [ ] `agent/api.py`：把 501 替换为真实业务

### 入口层

- [x] Streamlit 安装与主题配置（`.streamlit/config.toml`）
- [x] `web/app.py` 四页占位可启动
- [ ] `web/app.py`：对话页、出处抽屉、材料勾选
- [ ] `web/app.py`：办事向导四步进度与导出
- [ ] `web/app.py`：评测看板与三组对照
- [ ] `web/app.py`：管理后台上传与入库状态
- [ ] 手机端自适应

### 评测

- [ ] `data/eval/questions.csv`：150 题
- [ ] `eval/run_eval.py`：三组对照与消融
- [ ] `eval/report.md`：填写实测指标

### 工程

- [ ] `.env` 配置加载
- [ ] 请求日志与超时降级
- [ ] 管理接口鉴权
- [ ] Docker 镜像实际构建验证
- [ ] README 补“如何复现评测”

## 已知风险

- 已完成验证：Python 3.11.9 虚拟环境、`chromadb 1.5.9` 持久化读写、`streamlit 1.68.0` 启动、`compileall`、13 个 pytest、`uvicorn` 启动（`/api/health` 200，业务接口 501）。
- 系统默认 Python 3.14 可能缺少部分依赖轮子；本项目统一使用 `py -3.11` 创建的 `.venv`。
- `PyMuPDF`、`rank-bm25`、`jieba`、`python-docx` 尚未安装到 `.venv`；首次使用前执行 `pip install -r requirements.txt`。
- 骨架阶段所有业务接口返回 501，前端页面不能完成真实问答。
- 原始资料是否入库尚未确认，`.gitignore` 默认不提交 `data/raw/` 内容。
