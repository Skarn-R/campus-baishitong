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
- [X] `agent/api.py`：/api/eval/summary、`/api/ask` 的 ablation 消融字段

### 入口层

- [X] Streamlit 安装与主题配置（`.streamlit/config.toml`）
- [X] 主界面：对话 / 办事向导 / 管理后台（3 项导航）
- [X] 对话页（气泡、回答卡片、材料勾选、出处弹层、追问）
- [X] 办事向导（四步进度、材料清单、时间线、导出）
- [X] 管理后台独立侧栏：概览 / 知识库管理 / 通知管理 / 入库任务 / 评测看板 / 日志管理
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
- [X] 评测看板接真实数据（`/api/eval/summary`）
- [X] 日志管理：文件列表、级别/事件/关键词筛选、单日删除与清空

### 评测

- [X] `data/eval/questions.csv`：30 题基线评测集（10/6/8/6），正式资料到位后扩到 150
- [X] `eval/run_eval.py`：两组三组对照 + 四项消融，逐题 CSV / 汇总 JSON / 运行元信息
- [X] `eval/report.md`：由脚本自动生成实测指标与结论

### 工程

- [X] `.env` 配置加载：统一到 `config.py`，`TOP_K`/`RECALL_N`/`RRF_K`/`LLM_TEMPERATURE` 等键已真正生效
- [X] 请求日志与超时降级：结构化访问日志（不记问题原文）、检索/模型/天气降级 warn 日志
- [X] 日志落盘：按日 JSON Lines、保留 14 天自动清理、Docker 挂载持久化
- [X] 管理接口鉴权
- [ ] Docker 镜像实际构建验证（本机未安装 Docker，本次跳过）
- [X] README 补“如何复现评测”

## 已确认决策（2026-12-08 晚）

26. 日志落盘：`logs/app-YYYY-MM-DD.log`，每天一个，文件用 JSON Lines；控制台保持可读文本；uvicorn 访问日志不写入文件。
27. 保留策略：默认 14 天自动删除；`LOG_DIR`、`LOG_RETENTION_DAYS`、`LOG_LEVEL` 可在 `.env` 覆盖。
28. 后台第 6 个模块“日志管理”：目录/占用/保留天数、文件列表、最近 N 行（默认 200，可选 100/500/1000）、级别/事件/关键词筛选、单日删除与清空（均需勾选确认）。
29. 日志接口需 `X-Admin-Token`；查看与删除操作本身不写日志，避免自引用。
30. Docker Compose 增加 `./logs:/app/logs` 挂载，容器重建后日志保留。

## 已确认决策（2026-12-08）

20. 评测集：先做 30 题高质量基线集（single_hop 10 / cross_doc 6 / procedure 8 / refuse 6），标注“基于示例文档”，正式资料到位后扩到 150 题。
21. 答案判定：纯规则指标，不调用模型判分；出处命中看 `citations[].doc_id`，答案正确看标准答案分词覆盖率 ≥ 0.6，拒答正确要求回答包含约定的拒答话术。
22. 对照与消融：两组三组对照（有检索/无检索/有材料无引用、混合/仅BM25/仅向量）加三项消融（关 RRF、关重排、关引用校验）；通过 `/api/ask` 的可选 `ablation` 字段切换。
23. 评测产物：逐题明细 CSV、汇总 JSON、运行元信息、自动生成的 `eval/report.md`；管理后台评测看板接 `/api/eval/summary`。
24. 配置：新建 `config.py` 集中加载 `.env` 并接通所有键；日志只输出控制台，结构化且不记录问题原文、不记录 IP。
25. Docker：本机未安装 Docker，本次跳过镜像构建验证，保留未完成标记。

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
- 校历/电话/空教室工具仍待实现；办事向导、天气、反馈、评测已完成，但事项 YAML 与评测题都基于示例资料，正式资料到齐后需复核。
- 评测集只有 30 题且基于 3 篇示例文档；150 题与真实指标需等正式校园资料。
- 2026-12-08 基线实测（30 题）：完整系统答案正确 79.2%、出处命中 91.7%、拒答正确 83.3%、引用校验通过 73.3%、平均 2991 ms；无检索直答答案正确 54.2%、出处命中 0%、拒答正确 0%。仅 BM25 召回在本批小题库上略高于完整系统（83.3% vs 79.2%），说明当前本地哈希向量与词面重排尚未带来增益，后续换语义模型后需重测。
- 本次评测有 10/210 条回答在重试后仍降级为抽取式（约 4.8%），指标略偏低；正式测评前应确认网络与模型额度。
- 评测指标为纯规则判定，无法判断语义改写是否等价，覆盖率阈值 0.6 是可调的经验值。
- 重复运行评测时，大模型采样可能造成指标小幅波动。
- 流式首字延迟约 3—5 秒，来自大模型本身（提示词含 5 段材料）；后续可缩短材料或换更快的模型。
- 置信度改由后端按引用校验计算，同一问题多次提问可能在 high / medium 间浮动。
