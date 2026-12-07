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

## 已确认决策（2026-12-06）

8. 会话状态：先使用**内存字典**，适合当前单进程演示；多进程/持久化后续再换。
9. 管理员认证：`.env` 的 `ADMIN_PASSWORD` + 请求头 `X-Admin-Token`。
10. 评测集：在现有 7 列基础上增加 `difficulty`、`matter_id`。
11. 评测看板：新增 `/api/eval/summary`，不复用 `/api/stats`。
12. 原始资料：**不提交 Git**，`data/raw` 本地保留；旧版 `app/data/raw` 的 3 份小示例可供评审。
13. 第二模型：暂不接，保持 DeepSeek + 无 Key 抽取式兜底。
14. OCR：首版不做，不新增 `/api/ocr`。
15. Docker：Compose **只起后端**，Streamlit 本地 `streamlit run` 启动。

## 实现清单

### 知识层

- [X] `kb/parse.py`：PDF/Word/txt 解析，保留页码与表格
- [X] `kb/clean.py`：页码行、装饰行、空白清洗
- [X] `kb/chunk.py`：标题层级切块、13 字段元数据、稳定 ID
- [X] `kb/build_all.py`：解析 → 清洗 → 切块 → 建索引
- [X] Chroma 向量索引 + BM25 索引（本地哈希向量）
- [X] 单文档增量入库、版本替代与禁用/切块预览
- [X] `kb/notices.py`：通知存储与文档变动自动通知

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
- [X] `agent/session.py`：内存会话存储实现
- [X] `agent/sop/engine.py`：槽位状态机
- [X] `agent/sop/matters/*.yaml`：差旅报销、校园卡补办、缓考（示例草稿，待正式资料核实）
- [X] `agent/tools/`：天气（Open-Meteo）；校历、电话、空教室待数据源
- [X] `agent/api.py`：/api/search、/api/ask、/api/docs、/api/stats
- [X] `agent/api.py`：/api/admin/login、/api/admin/logout、/api/admin/tasks
- [X] `agent/api.py`：/api/upload（异步）、/api/ingest、文档切块/禁用
- [X] `agent/api.py`：/api/tools/weather、/api/feedback；其余工具仍 501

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
- [X] 管理登录、知识库上传/任务/切块/禁用
- [X] 对话流式输出（SSE：meta / citations / delta / final）
- [X] 流式 UI React removeChild：单一固定占位符逐段纯文本更新
- [X] 通知模块：侧栏最新 3 条 + 详情弹窗 + 全部通知弹窗，后台“通知管理”
- [ ] 手机端自适应实测

### 评测

- [ ] `data/eval/questions.csv`：150 题
- [ ] `eval/run_eval.py`：三组对照与消融
- [ ] `eval/report.md`：填写实测指标

### 工程

- [ ] `.env` 配置加载
- [ ] 请求日志与超时降级
- [X] 管理接口鉴权
- [ ] Docker 镜像实际构建验证
- [ ] README 补“如何复现评测”

## 已确认决策（2026-12-07）

16. 流式输出：出处先出，正文流式，结束后补置信度；`stream=false` 保留给评测。
17. 缓存：暂不加。分析结论：耗时主要在大模型首字延迟（约 3—5 秒），精确缓存可行，但需在上传/禁用/重建时清空；办事向导做成多轮后 procedure 路由不能缓存。如要加，建议内存精确缓存。
18. 演示模式：本次不删除，“删除演示模块”需求搁置。
19. 通知：手动发布 + 自动生成；字段含分类、置顶、有效期、关联文档/链接；侧栏最新 3 条 + 详情弹窗 + 全部通知弹窗；后台新增第 5 个模块“通知管理”；未做未读红点与“问一问”。

## 已知风险

- 已完成验证：18 个 pytest 通过；示例文档 3 篇 / 16 块建库成功；有效问题高置信带出处，“游泳馆”正确拒答；管理员登录、异步上传、版本替代、切块预览与禁用实测通过。
- 系统默认 Python 3.14 可能缺少部分依赖轮子；本项目统一使用 `py -3.11` 创建的 `.venv`。
- 解析与检索依赖（PyMuPDF、rank-bm25、python-docx、jieba）已安装。
- 向量一路是本地字符哈希，重排是词面重合，二者不是语义模型；后续可替换为 bge 或云 API。
- `DEEPSEEK_API_KEY` 尚未填写，当前走抽取式回答；填入 `campus-guide/.env` 后自动切换。
- 管理员 token 存在进程内存，默认 8 小时有效，服务重启后需重新登录。
- 示例文档已复制到 `data/raw/`（被 `.gitignore` 忽略，未提交）；正式校园资料仍需收集。
- 校历/电话/空教室工具与评测仍待实现；办事向导与天气/反馈已完成，但事项 YAML 是示例草稿，正式资料到齐后需复核。
- 流式首字延迟约 3—5 秒，来自大模型本身（提示词含 5 段材料）；后续可缩短材料或换更快的模型。
- 置信度改由后端按引用校验计算，同一问题多次提问可能在 high / medium 间浮动。
