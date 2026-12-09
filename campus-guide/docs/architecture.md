# 校园百事通 · 架构说明

## 分层

| 层 | 目录 | 职责 |
|---|---|---|
| 入口层 | `web/` | 主界面三页：对话 / 办事向导 / 管理后台；管理后台独立侧栏五模块：概览 / 知识库管理 / 通知管理 / 入库任务 / 评测看板。默认空态通过 HTTP 调后端，演示模式读取 `web/demo_data.py` |
| 编排层 | `agent/` | 路由、生成、会话、办事状态机、工具调用 |
| 检索层 | `retrieval/` | 双路召回、RRF、重排、引用校验 |
| 知识层 | `kb/` | 解析、清洗、切块、元数据、建索引 |
| 模型与工具 | `agent/llm.py`、`agent/tools/` | 模型客户端与外部工具适配 |

横切能力：

- 评测：`eval/`，只调 `POST /api/ask`。
- 运维：`GET /api/health`、`GET /api/stats`。
- 安全：`POST /api/admin/login` 与管理接口的 `X-Admin-Token`。

## 依赖方向

```text
web/app.py
    │ HTTP
    ▼
agent/api.py
    │
    ▼
agent/router.py · agent/generate.py · agent/sop/engine.py · agent/tools/
    │
    ▼
retrieval/service.py
    │
    ▼
retrieval/hybrid.py · retrieval/rerank.py · retrieval/cite.py
    │
    ▼
kb/parse.py · kb/clean.py · kb/chunk.py
```

约束：

- 禁止反向依赖；`kb/` 不得 import `agent/` 或 `retrieval/`。
- `eval/` 只允许通过 HTTP 访问系统，不得 import 业务模块。
- `web/` 只通过 HTTP 访问系统。

## 数据流

```text
data/raw/*.pdf|docx|txt
    │ kb/parse.py
    ▼
data/parsed/*（保留页码）
    │ kb/clean.py
    ▼
清洗后文本
    │ kb/chunk.py
    ▼
data/chunks.jsonl（13 字段元数据）
    │ 建索引
    ▼
Chroma 向量库 + BM25 索引
    │ retrieval/
    ▼
候选知识块（带页码与章节）
    │ agent/
    ▼
结构化回答卡片
```

## 当前实现状态

- 知识层：`parse` / `clean` / `chunk` / `build_all` 已实现；示例文档 3 篇切出 16 块。
- 检索层：`LocalHashEmbedder`（字符 bigram 哈希向量）+ BM25 + RRF + `LocalOverlapReranker` 词面重排；Chroma 持久化。
- 编排层：规则路由、材料约束生成、无 Key 抽取式兜底、逐句引用校验、拒答阈值。
- 管理认证：`.env ADMIN_PASSWORD` + 内存 token（8h）+ `X-Admin-Token`。
- 知识库管理：异步上传任务、单文档增量索引、同标题自动版本替代、禁用/切块预览。
- 接口：26 个 API 路径涵盖问答检索、管理认证与知识库管理、通知、办事向导、工具和反馈；天气接入 Open-Meteo，校历/电话/空教室因数据源待确认仍返回 501。
- 流式问答：`/api/ask` 在 `stream=true` 时以 SSE 推送 meta → citations → delta* → final；模型只输出带 `[n]` 的纯文本，置信度由后端按引用校验计算。
- 通知：`kb/notices.py` 存储，`data/notices.json`；手动发布 + 文档入库/替代/禁用自动生成；侧栏显示最新 3 条，详情与“全部通知”用弹窗。
- 配置：`campus-guide/config.py` 统一加载 `.env` 并读取全部键；各模块不再直接读 `os.environ`。
- 日志：HTTP 中间件输出结构化访问日志（方法/路径/状态码/耗时/请求 ID，不含问题原文与 IP）；检索不足、模型失败、天气降级写 warn。
- 评测：`data/eval/questions.csv` 30 题基线集；`eval/run_eval.py` 走 HTTP 跑两组三组对照与四项消融，产物写入 `eval/results/` 并自动生成 `eval/report.md`；`GET /api/eval/summary` 供看板读取。
- 前端：主界面 3 页 + 管理后台 5 模块；空态已接真实 ask/docs/stats/upload/tasks/notices/eval，演示模式使用 `web/demo_data.py`。

## 目录与分工映射

| 分工 | 负责目录 | 交付物 |
|---|---|---|
| A · 数据 | `kb/`、`data/`、`eval/` | 知识库、评测集、指标 |
| B · 后端 | `agent/`、`retrieval/` | 接口、检索、生成、向导 |
| C · 前端 | `web/` | 主界面 3 页、后台 5 模块、出处抽屉、通知、看板 |
| D · 材料 | `docs/` | 申报书、PPT、视频、答辩 |

## 非目标

- 不做教务系统对接，不查个人成绩、不代选课。
- 不采集个人信息，知识库只使用公开文件。
- 首版只覆盖少量高频事项，不做全科覆盖。
- 不在首版引入消息队列、关系数据库、分布式缓存等需求文档未提及的组件。

## 待确认

见 `TODO.md`。
