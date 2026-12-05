# 校园百事通 · 架构说明

## 分层

| 层 | 目录 | 职责 |
|---|---|---|
| 入口层 | `web/` | 主界面三页：对话 / 办事向导 / 管理后台；管理后台独立侧栏四模块：概览 / 知识库管理 / 入库任务 / 评测看板。默认空态通过 HTTP 调后端，演示模式读取 `web/demo_data.py` |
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

## 目录与分工映射

| 分工 | 负责目录 | 交付物 |
|---|---|---|
| A · 数据 | `kb/`、`data/`、`eval/` | 知识库、评测集、指标 |
| B · 后端 | `agent/`、`retrieval/` | 接口、检索、生成、向导 |
| C · 前端 | `web/` | 四页界面、出处抽屉、看板 |
| D · 材料 | `docs/` | 申报书、PPT、视频、答辩 |

## 非目标

- 不做教务系统对接，不查个人成绩、不代选课。
- 不采集个人信息，知识库只使用公开文件。
- 首版只覆盖少量高频事项，不做全科覆盖。
- 骨架阶段不引入消息队列、关系数据库、分布式缓存等需求文档未提及的组件。

## 待确认

见 `TODO.md`。
