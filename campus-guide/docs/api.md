# 校园百事通 · 接口契约

已实现：`/api/search`、`/api/ask`、`/api/docs`、`/api/stats`、`/api/upload`、`/api/ingest`、
管理员登录/登出/任务、文档切块预览与禁用。
`/api/tools/{name}`、`/api/feedback` 仍返回 `501`。
请求与响应字段在此冻结；实现阶段不得擅自增删字段。

## 通用约定

- Base URL：`http://127.0.0.1:8000`
- 编码：UTF-8，`Content-Type: application/json`
- 管理接口需请求头：`X-Admin-Token: <token>`
- 管理 token 由 `POST /api/admin/login` 签发，默认 8 小时有效，存于服务进程内存。
- 参数校验失败：`422 Unprocessable Entity`
- 业务未实现：`501 Not Implemented`
- 错误体：`{"detail": "<说明>"}`

## 1. `POST /api/search` · 检索层

执行向量召回 + BM25 召回 + RRF 融合 + 重排。

请求字段：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | 是 | 用户问题 |
| `top_k` | int | 否 | 返回条数；为空时使用配置 |
| `filters` | object | 否 | `{role, dept, audience}` |

响应字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `chunks[]` | array | 命中知识块 |
| `chunks[].chunk_id` | string | 块唯一标识 |
| `chunks[].text` | string | 块正文 |
| `chunks[].doc_title` | string | 文档标题 |
| `chunks[].section_path` | string | 标题路径 |
| `chunks[].page` | int \| null | 页码 |
| `chunks[].score` | float | 相关性分数 |
| `chunks[].source_url` | string \| null | 原文链接 |

错误：`400`（query 为空）；正常返回 `200`，知识库为空时 `chunks` 为空数组。
当前向量为本地字符哈希，重排为词面重合打分。

## 2. `POST /api/ask` · 编排层

路由 → 检索 → 生成 → 引用校验 → 组装卡片。

请求字段：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | 是 | 用户问题 |
| `session_id` | string | 否 | 多轮会话标识 |
| `user` | object | 否 | `{role, college}` |
| `stream` | bool | 否 | 是否流式返回；默认 false |

响应字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `msg_id` | string | 消息 ID |
| `route` | enum | `qa` / `procedure` / `chitchat` / `invalid` |
| `answer` | string | 回答正文，含 `[n]` |
| `citations[]` | array | `{idx, chunk_id, doc_title, section_path, page, snippet, source_url}` |
| `checklist[]` | array | `{item, where, done}` |
| `confidence` | object | `{level, score, reason}` |
| `followups[]` | array | 追问建议 |
| `latency_ms` | int | 服务端耗时 |

错误：`400`（query 为空）；正常返回 `200`。未配置 DeepSeek Key 时自动走抽取式回答；
检索最高分低于 `REFUSE_SCORE`（默认 0.15）时返回拒答，`citations` 为空。

## 3. `GET /api/tools/{name}` · 工具层

| 查询参数 | 适用工具 | 说明 |
|---|---|---|
| `city` | weather | 城市名 |
| `keyword` | calendar | 校历关键词 |
| `month` | calendar | 月份 |
| `dept` | contact | 部门名 |
| `building` | classroom | 楼栋名 |

响应：`{name, data, summary}`。错误：`501`。

## 4. `POST /api/feedback` · 编排层

请求：`{msg_id, rating: "up"|"down", comment?}`。
响应：`{ok}`。错误：`501`。

## 5. `GET /api/stats` · 横切·评测运维

响应：`{docs, chunks, built_at, llm, model, avg_latency_ms}`。
错误：正常返回 `200`。

## 6. `POST /api/upload` · 知识层（管理）

`multipart/form-data`，上传后立即返回任务 ID，后台线程解析、切块并增量建索引。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `file` | file | 是 | `.pdf` / `.docx` / `.txt` / `.md` |
| `dept` | string | 是 | 发布部门 |
| `effective_date` | string | 是 | 生效日期，`YYYY-MM-DD` |
| `title` | string | 否 | 留空自动从正文/文件名提取 |
| `audience` | string | 否 | 适用人群，逗号分隔 |
| `source_url` | string | 否 | 原文链接 |

响应：`{ok, task_id}`。错误：`400`（缺字段/格式错误）、`401`、`503`（未配置口令）。

## 7. `POST /api/ingest` · 知识层（管理）

请求：`{mode: "full"|"incremental", dry_run: bool}`。
响应：`{ok, docs, chunks}`。当前 `incremental` 也按全量重建处理。
错误：`401`、`503`。

## 8. `GET /api/docs` · 知识层

响应：

| 字段 | 类型 | 说明 |
|---|---|---|
| `docs[]` | array | `{doc_id, title, file, original_file, dept, pages, chunks, effective_date, status, audience, superseded_by, uploaded_at}` |
| `chunks` | int | 总块数 |
| `built_at` | string \| null | 最近构建时间 |
| `errors[]` | array | 解析失败文件与原因 |

错误：正常返回 `200`；知识库为空时 `docs` 为空数组。

## 9. `POST /api/admin/login` · 横切·安全

请求：`{password}`。响应：`{token, expires_in}`。
错误：`401`（口令错误）、`503`（未配置 `ADMIN_PASSWORD`）。

## 10. `GET /api/health` · 横切·评测运维

响应：`{status: "ok", version}`。状态码：`200`。

## 11. `POST /api/admin/logout` · 横切·安全

请求头：`X-Admin-Token`。响应：`{ok}`。错误：`401`、`503`。

## 12. `GET /api/admin/tasks` · 知识层（管理）

返回最近入库任务，按创建时间倒序。

| 字段 | 类型 | 说明 |
|---|---|---|
| `tasks[].task_id` | string | 任务 ID |
| `tasks[].status` | string | 排队中 / 解析中 / 已完成 / 失败 |
| `tasks[].progress` | int | 0—100 |
| `tasks[].file` | string | 存储文件名 |
| `tasks[].title` | string \| null | 文档标题 |
| `tasks[].message` | string \| null | 结果或错误说明 |
| `tasks[].created_at` | string | 创建时间 |
| `tasks[].finished_at` | string \| null | 完成时间 |

错误：`401`、`503`。

## 13. `GET /api/admin/tasks/{task_id}` · 知识层（管理）

返回单个任务，字段同上。错误：`401`、`404`、`503`。

## 14. `GET /api/docs/{doc_id}/chunks` · 知识层（管理）

返回某文档的全部切块：`{doc_id, chunks[]}`，每块含 `chunk_id`、`page`、`section_path`、`text`、`status`。
错误：`401`、`404`、`503`。

## 15. `POST /api/docs/{doc_id}/disable` · 知识层（管理）

把文档标记为“已失效”，从检索中排除，不物理删除原文。
响应：`{ok, doc_id}`。错误：`401`、`404`、`503`。

## 内部模块契约

| 模块 | 函数/方法 | 输入 | 输出 |
|---|---|---|---|
| `kb.parse` | `parse_document(path)` | 文件路径 | `list[ParsedPage]` |
| `kb.chunk` | `chunk_document(pages, meta, chunk_size, overlap)` | 页文本、文档元数据 | `list[ChunkMetadata]` |
| `retrieval.hybrid` | `HybridRetriever.search(query, top_k, filters)` | 查询、条数、过滤 | `list[SearchHit]` |
| `retrieval.rerank` | `Reranker.score(query, candidates)` | 查询、候选文本 | `list[float]` |
| `retrieval.cite` | `verify_citations(answer, citations)` | 答案、引用原文 | `list[CitationProblem]` |
| `agent.router` | `IntentRouter.route(query)` | 查询 | `RouteResult` |
| `agent.generate` | `AnswerGenerator.generate(query, chunks)` | 查询、知识块 | `GenerationResult` |
| `agent.sop` | `SOPEngine.step(state, slot, value)` | 会话状态、槽位 | `SOPTurn` |
| `agent.tools` | `call_tool(name, params, timeout)` | 工具名、参数、超时 | `ToolResult` |
| `kb.manage` | `ingest_document(path, meta)` | 文件、元数据 | 文档信息、块数、被替代文档 |
| `kb.manage` | `disable_document(doc_id)` | 文档 ID | 更新后的文档信息 |
| `kb.manage` | `get_doc_chunks(doc_id)` | 文档 ID | 块列表 |
