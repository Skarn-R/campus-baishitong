# TODO

## 已确认决策

- [X] 新建 `campus-guide/`，不改动现有 `app/`
- [X] 后端 FastAPI + uvicorn
- [X] 前端 Streamlit
- [X] 嵌入/重排先接云 API，保留本地适配器接口
- [X] 向量库 Chroma + BM25
- [X] 办事事项配置用 YAML
- [X] 骨架暴露 10 个接口
- [X] 目录按技术层划分
- [X] Docker Compose 只起后端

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

- [X] `kb/parse.py`：PDF/Word/txt 解析，保留页码与表格
- [X] `kb/clean.py`：页码行、装饰行、空白清洗
- [X] `kb/chunk.py`：标题层级切块、13 字段元数据、稳定 ID
- [X] `kb/build_all.py`：解析 → 清洗 → 切块 → 建索引
- [X] Chroma 向量索引 + BM25 索引（本地哈希向量）

### 检索层

- [X] Chroma 安装与持久化读写验证（`chromadb 1.5.9`，`data/chroma`）
- [X] `retrieval/store.py`：Chroma 客户端工厂（关闭匿名遥测）
- [X] `retrieval/embed.py`：本地哈希向量（云 / 本地 bge 作为后续替换）
- [X] `retrieval/hybrid.py`：BM25 + 向量双路召回、RRF 融合
- [X] `retrieval/rerank.py`：本地词面重排（bge-reranker 作为后续替换）
- [X] `retrieval/cite.py`：逐句引用校验
- [X] `retrieval/service.py`：检索门面

### 编排层

- [X] `agent/llm.py`：DeepSeek 客户端 + 无 Key 兜底
- [X] `agent/router.py`：规则意图路由
- [X] `agent/generate.py`：材料约束生成 + 抽取式回答
- [ ] `agent/session.py`：会话存储实现
- [ ] `agent/sop/engine.py`：槽位状态机
- [ ] `agent/sop/matters/*.yaml`：差旅报销、校园卡补办、缓考
- [ ] `agent/tools/`：天气、校历、电话、空教室
- [X] `agent/api.py`：/api/search、/api/ask、/api/docs、/api/stats
- [ ] `agent/api.py`：/api/tools、/api/feedback、/api/upload、/api/ingest、/api/admin/login

### 入口层

- [X] Streamlit 安装与主题配置（`.streamlit/config.toml`）
- [X] 主界面：对话 / 办事向导 / 管理后台（3 项导航）
- [X] 对话页（气泡、回答卡片、材料勾选、出处弹层、追问）
- [X] 办事向导（四步进度、材料清单、时间线、导出）
- [X] 管理后台独立侧栏：概览 / 知识库管理 / 入库任务 / 评测看板
- [X] 管理后台登录门禁（空态）；演示模式跳过
- [X] 管理后台“返回主界面”
- [X] 评测看板并入管理后台
- [X] 左侧导航下方「最近通知」
- [X] 演示模式开关与 `web/demo_data.py`
- [X] 接真实 `/api/ask`、`/api/docs`、`/api/stats`
- [ ] 接真实 `/api/upload`、`/api/ingest`、`/api/admin/login`
- [ ] 手机端自适应实测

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

- 已完成验证：19 个 pytest 通过；示例文档 3 篇 / 16 块建库成功；有效问题高置信带出处，“游泳馆”正确拒答；前后端启动正常。
- 系统默认 Python 3.14 可能缺少部分依赖轮子；本项目统一使用 `py -3.11` 创建的 `.venv`。
- 解析与检索依赖（PyMuPDF、rank-bm25、python-docx、jieba）已安装。
- 向量一路是本地字符哈希，重排是词面重合，二者不是语义模型；后续可替换为 bge 或云 API。
- `DEEPSEEK_API_KEY` 尚未填写，当前走抽取式回答；填入 `campus-guide/.env` 后自动切换。
- 示例文档已复制到 `data/raw/`（被 `.gitignore` 忽略，未提交）；正式校园资料仍需收集。
- 办事向导、工具调用、上传/入库/管理认证、评测仍待实现。
