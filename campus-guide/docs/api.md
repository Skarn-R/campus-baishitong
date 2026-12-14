# 校园百事通 · 接口契约

已实现：`/api/search`、`/api/ask`、`/api/docs`、`/api/stats`、`/api/upload`、`/api/ingest`、
管理员登录/登出/任务、文档切块预览与禁用、通知（公开列表 + 管理端增删改）、
办事向导、天气工具、反馈、评测汇总。`/api/ask` 支持 SSE 流式与评测用消融模式。
`/api/tools/{name}` 与 `/api/feedback` 已实现（weather 接入 Open-Meteo；calendar/contact/classroom 因数据源待确认仍返回 `501`）。
请求与响应字段在此冻结；实现阶段不得擅自增删字段。

共 28 个唯一路径、32 个 HTTP 操作。代码按业务域拆分在 `agent/api/routers/` 下，字段定义统一在 `agent/api/models.py`。`tests/test_api_routers.py` 校验路径与操作总数。

| 路由模块 | 业务域 | 本章节 |
|---|---|---|
| `routers/search.py` | 检索 | 1 |
| `routers/ask.py` | 问答 | 2 |
| `routers/tools.py` | 工具 | 3 |
| `routers/ops.py` | 运维 | 4、5、10 |
| `routers/kb.py` | 知识库管理 | 6、7、8、12、13、14、15 |
| `routers/auth.py` | 管理认证 | 9、11 |
| `routers/notices.py` | 通知 | 16—20 |
| `routers/sop.py` | 办事向导 | 21 |
| `routers/eval.py` | 评测 | 22 |
| `routers/logs.py` | 日志管理 | 23—26 |
| `routers/campus.py` | 校园内容 | 27、28 |

## 通用约定

- Base URL：`http://127.0.0.1:8000`
- 编码：UTF-8，`Content-Type: application/json`
- 管理接口需请求头：`X-Admin-Token: <token>`
- 管理 token 由 `POST /api/admin/login` 签发，默认 8 小时有效，存于服务进程内存。
- 参数校验失败：`422 Unprocessable Entity`
- 业务未实现：`501 Not Implemented`
- 错误体：`{"detail": "<说明>"}`

## 1. `POST /api/search` · 检索层

执行向量召回、BM25 召回、RRF 融合和重排。前端“资料检索”仅发送原问题，独立于对话历史，模型调用数为零。接口返回原始候选，前端过滤零分结果、按文档分组并标出可能相关的弱命中。分数表示查询与正文的词面相关性。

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
| `chunks[].doc_id` | string | 所属文档 ID |
| `chunks[].text` | string | 块正文 |
| `chunks[].doc_title` | string | 文档标题 |
| `chunks[].section_path` | string | 标题路径 |
| `chunks[].page` | int \| null | 页码 |
| `chunks[].score` | float | 相关性分数 |
| `chunks[].source_url` | string \| null | 原文链接 |

错误：`400`（query 为空）；正常返回 `200`，知识库为空时 `chunks` 为空数组。
当前向量为本地字符哈希，重排为词面重合打分。

## 2. `POST /api/ask` · 编排层

按 `profile` 选择处理流程。原有客户端省略该字段时仍使用兼容流程。新版对话页显式选择 `smart`。

请求字段：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `query` | string | 是 | 用户问题 |
| `session_id` | string | 否 | 多轮会话标识 |
| `profile` | string | 否 | 默认 `legacy`。选用 `smart` 时同时传入非空 `ablation` 返回 422 |
| `progress` | boolean | 否 | 默认 false。智能问答流式请求开启后接收阶段进度 |
| `stream_mode` | string | 否 | 默认 `section`。智能问答流式请求使用 `sentence` 启用逐句出处、分项状态和显式取消 |
| `context` | object | 否 | 追问上下文，含 `active_topic`、可选 `active_matter_id` 和 `recent_turns`。近期每轮含 `query`、`topic`，服务端默认截取最近 3 轮和合计 1500 字符。仅用于理解问题，`pending_field` 为预留字段 |
| `user` | object | 否 | `{role, college}` |
| `stream` | bool | 否 | 是否流式返回；默认 false |
| `ablation` | enum \| null | 否 | 评测用消融模式：`vector_only` / `bm25_only` / `no_rrf` / `no_rerank` / `no_cite` / `no_retrieval`；`no_cite` 使用不要求行内引用的提示词并跳过引用校验；默认 null 即完整系统 |

响应字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `msg_id` | string | 消息 ID |
| `route` | enum | `qa` / `procedure` / `chitchat` / `invalid` |
| `answer` | string | 回答正文，含 `[n]` |
| `citations[]` | array | `{idx, chunk_id, doc_id, doc_title, section_path, page, snippet, source_url}` |
| `checklist[]` | array | `{item, where, done}` |
| `confidence` | object | `{level, score, reason}` |
| `followups[]` | array | 追问建议 |
| `problems[]` | array | 引用校验问题，`{sentence, reason}`；无问题时为空 |
| `latency_ms` | int | 服务端耗时 |
| `generation_source` | enum | `llm`、`extractive`、`direct` 或 `none`；显式标记模型生成、抽取式兜底、无检索直答或未调用生成器 |
| `profile` | string | 实际处理策略 |
| `planner_source` | enum | `rule`、`llm` 或 `none`，表示规划来源 |
| `model_calls` | int | 模型逻辑调用数，智能问答最多 2 次，网络重试另计 |
| `model_attempts` | int 或 null | 智能问答 JSON 与逐句 SSE 最终响应记录上游 HTTP 尝试数，含重试。排队失败未发请求时为 0 |
| `timings_ms` | object | 智能问答阶段耗时，可能包含 `planning_ms`、`retrieval_ms`、`verification_ms`、`generation_ms`、`first_verified_ms` 和 `total_ms` |
| `result_status` | string 或 null | 智能问答返回 `answered`、`partial`、`clarify`、`refused`、`unavailable` 或 `interrupted`。旧版为 null |
| `sections` | array | 智能问答分项结果，兼容流程为空数组 |
| `matter`、`steps` | object 或 null、array | 兼容旧版办事信息，智能问答使用分项向导入口 |
| `ablation` | string \| null | 本次请求的消融模式 |

### 智能问答

请求示例

```json
{"query":"补办校园卡和缓考分别需要什么材料？","profile":"smart","stream":true,"progress":true,"stream_mode":"sentence"}
```

每项包含 `task_id`、`topic`、`status`、`answer`、`citation_indices`、`matter_id`、`guide_available` 和 `followups`。分项状态包括 `answered`、`partial`、`refused`、`clarify`、`conflict` 和 `interrupted`。引用编号指向顶层 `citations[].idx`，同一资料可以被多项使用。向导入口只传有效的 `matter_id` 给 `POST /api/sop/start`。

普通请求和流式最终响应共享业务状态。缺少模型配置、连接失败或模型超时返回 `unavailable`，由用户选择重试或手动检索。模型规划格式有误且规则无法可靠拆分时返回 `clarify`。仅部分事项有依据时分别展示。请求为空返回 400，字段格式或长度错误返回 422，问答限流返回 429。

### 兼容问答

未配置 DeepSeek Key 时自动走抽取式回答。
检索无命中或最高分低于 `REFUSE_SCORE`（默认 0.15）时，回答会说明暂未查到相关规定，`citations` 为空；有弱命中时还会通过 `followups` 提供澄清建议。

对于明确的并列提问，各子问题分别检索，过滤低于 `REFUSE_SCORE` 的块后轮流取材，按 `chunk_id` 去重。合并预算至少为每个子问题预留两个位置；可共享同一块，缺少证据时不拿其他事项的材料补答。

整条拒答、无有效引用或回答中断时，默认问答置信度为 `low`。部分拒答保留已验证部分的引用，最高为 `medium`。完整回答仍结合可验证事实与校验问题判断置信度。

### 流式（`stream: true`）

响应类型为 `text/event-stream`。正常流从 `meta` 开始，以可选的 `citations` 和必有的 `final` 结束。进度、心跳、重试、分项和正文事件可在中间交错。下表中的逐句事件仅在 `profile=smart`、`stream=true`、`stream_mode=sentence` 同时启用时出现。

| 事件 | data | 说明 |
|---|---|---|
| `meta` | `{msg_id, route, request_id?, cancel_token?}` | 路由结果。逐句模式额外提供取消凭证 |
| `progress` | `{stage, message, task_count?, completed?}` | 仅智能问答显式开启。阶段包括 planning、retrieval、generation、verification，可在正文片段之间出现 |
| `heartbeat` | `{elapsed_ms}` | 智能问答开启 `progress` 后在等待期间定期发送。其他流可收到 SSE 注释保活 |
| `tasks` | `{tasks: [{task_id, topic}]}` | 逐句模式的事项顺序，在对应正文前发出 |
| `delta` | `{text, task_id?, seq?, citations?}` | 逐句模式只发送已校验的完整句子。携带所属事项、从 1 开始的单调递增序号和本句所用的出处 |
| `section_done` | `AnswerSection` | 逐句模式的分项结论。可保留其中的已核验内容及资料不足或澄清说明 |
| `retry` | `{attempt, delay_ms}` | 逐句模式中，上游将于退避后进行的物理尝试。尝试号在每次逻辑调用内计数 |
| `citations` | `Citation[]` | 正文结束后仅发送实际引用且校验通过的块；没有合格块或拒答时不发送 |
| `final` | `AskResponse` | 含置信度与引用校验后的结果。同一响应中的出处编号保持一致 |
| `error` | `{detail}` | 生成过程出错，之后不再有 `final` |
| `cancelled` | `{status: "cancelled"}` | 逐句模式主动取消后的终止事件，之后不再发送 `final` |

收到 `final` 时以其正文、分项和出处为准。流因取消或异常结束时，可保留此前收到的逐句正文及其出处，并标记为已停止或回答中断。`idx` 对应正文 `[n]`，可能不连续，按 `idx` 合并出处。完整拒答的出处为空。旧版 `legacy` 的流式片段仍按原契约由 `final` 校正。

### `POST /api/ask/{request_id}/cancel`

客户端以 `meta.request_id` 构造路径，并发送 `{"token":"<meta.cancel_token>"}`。取消凭证只用于本次请求，客户端应避免把它写入历史或日志。未收到 `meta` 时可直接关闭 SSE 连接。

返回 `200` 和 `{"status":"cancelling"}` 表示取消已登记。重复取消返回相同状态。若正常结束先于取消，则返回 `{"status":"finished"}`。未知请求、凭证错误或登记过期统一返回 `404`。结束登记最多保留 120 秒和最近 512 条。取消表位于单一后端进程，部署多个工作进程时需要确保取消和原 SSE 请求到达同一进程。

## 3. `GET /api/tools/{name}` · 工具层

`weather` 接入 Open-Meteo：必填 `city`，查询该城市当地时区的当天预报（日最高/最低温、天气、最高降水概率、逐小时温度/降水）。天气服务超时或不可用时仍返回 200，`data.available=false` 并提供 `summary` 降级提示。未提供城市返回 422。`calendar`、`contact`、`classroom` 暂返回 501（数据源待确认）；未知工具返回 404。

| 查询参数 | 适用工具 | 说明 |
|---|---|---|
| `city` | weather | 城市名 |
| `keyword` | calendar | 校历关键词 |
| `month` | calendar | 月份 |
| `dept` | contact | 部门名 |
| `building` | classroom | 楼栋名 |

响应：`{name, data, summary}`。错误：天气服务错误不转为 HTTP 错误，响应体 `data.available=false`；其余未实现工具返回 `501`。

## 4. `POST /api/feedback` · 编排层

请求：`{msg_id, rating: "up"|"down", comment?}`。
响应：`{ok}`。每个 `msg_id` 仅保留最新反馈，记录到 `data/feedback.jsonl`（本地忽略，不提交）；不记录用户身份或 IP。`msg_id` 1–80 字，`comment` 最长 1000 字。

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
错误：`401`（口令错误）、`503`（未配置管理员口令）。登录优先校验 `ADMIN_PASSWORD_HASH`，否则使用 `ADMIN_PASSWORD`；管理接口要求至少配置其中一个。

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

## 16. `GET /api/notices` · 通知（对外）

查询参数：`category`（教务/后勤/财务/学工/其他，可选）、`limit`（默认 20，最大 100）。
只返回“上线”且未过期的通知，置顶在前，其次按发布时间从新到旧。

响应：`{notices[]}`，每条含 `notice_id`、`title`、`content`、`dept`、`category`、`pinned`、
`publish_at`、`expires_at`、`doc_id`、`doc_title`、`link`、`source`（手动/自动）、`state`。

## 17. `GET /api/admin/notices` · 通知（管理）

返回全部通知，含“已下线”“已过期”（`state` 区分）。错误：`401`、`503`。

## 18. `POST /api/admin/notices` · 通知（管理）

请求：`{title, content, dept?, category?, pinned?, expires_at?, doc_id?, link?}`。
`title` 必填且 60 字内，`content` 必填，`category` 须为 教务/后勤/财务/学工/其他（默认其他），
`expires_at` 为 `YYYY-MM-DD`，`doc_id` 必须存在于知识库。响应：`NoticeInfo`。
错误：`400`、`401`、`503`。

## 19. `PUT /api/admin/notices/{notice_id}` · 通知（管理）

只传需要修改的字段，另可传 `status: "上线" | "已下线"` 上下线。`expires_at` 传空字符串表示清除截止日期。
错误：`400`、`401`、`404`、`503`。

## 20. `DELETE /api/admin/notices/{notice_id}` · 通知（管理）

响应：`{ok, notice_id}`。错误：`401`、`404`、`503`。

### 自动通知

文档变动时由 `kb/manage.py` 自动生成通知（`source` 为“自动”，分类按发布部门推测，推测不到为“其他”）：

| 事件 | 通知标题 | 说明 |
|---|---|---|
| 入库完成 | 【新文档发布】标题 | 新文档生效 |
| 旧版被替代 | 【版本更新】标题 | 替代时只发这一条，不再同时发“新文档发布” |
| 文档被禁用 | 【文档失效】标题 | 禁用后不再用于回答 |

通知数据存于 `data/notices.json`（不提交 Git）。

## 21. `GET /api/matters`、`POST /api/sop/start`、`POST /api/sop/{session_id}/step`、`POST /api/sop/{session_id}/cancel` · 办事向导

事项列表 `matters[]` 返回 YAML 配置的 `id`、`name`、`description`（卡片简介）、`aliases`、`draft_notice` 与 `source_title`。`/api/sop/start` 请求 `{matter_id, session_id?}`，返回 `SOPResponse`（新建/复用 session_id、当前问题、缺失槽位、草稿提示）。step 请求 `{session_id, value}`；输入“上一步”回退，输入“重来”重置，输入“取消/退出”或“换话题”终止。完成后返回 steps、checklist、office、deadline。会话暂存内存，服务重启后清空。事项文件基于旧版项目示例资料，明确标注草稿，不构成正式校规。

## 22. `GET /api/eval/summary` · 横切·评测运维

读取 `eval/results/<YYYYMMDD_HHMMSS>/summary.json`（由 `eval/run_eval.py` 按批次生成）。
可选查询参数 `run` 指定批次；省略时返回最新一批。没有时间目录时回退到旧的扁平
`eval/results/summary.json`。任何结果都不存在时仍返回 200，`available=false`；
指定了不存在的批次返回 `404`。

字段：`available`、`run_id`、`available_runs[]`（按时间倒序）、`generated_at`、`total_questions`、`run_meta`、
`compare_rag[]`、`compare_recall[]`、`ablation[]`；每组指标含 `mode`、`label`、
`questions`、`answered`、`answer_questions`、`refuse_questions`、`cite_hit_rate`、
`answer_correct_rate`、`refuse_correct_rate`、`citation_pass_rate`、`avg_latency_ms`、
`p50_latency_ms`、`p95_latency_ms`、`request_errors`、`degraded_answers`。`citation_pass_rate` 在 `no_cite` 无引用要求组为 `null`；错误请求不计入质量率和延迟，降级数只统计成功响应。没有对应题型的比率不作为结论（看板显示 `—`）。

## 23. `GET /api/admin/logs` · 日志（管理）

返回日志目录概况与按日文件列表。需 `X-Admin-Token`。
字段：`directory`、`retention_days`、`total_size_bytes`、`file_count`、
`files[]`（`name`、`date`、`size_bytes`、`lines`，按日期倒序）。错误：`401`、`503`。

## 24. `GET /api/admin/logs/{name}` · 日志（管理）

读取指定日志文件最近 N 行并筛选。查询参数：`limit`（默认 200，最大 2000）、
`level`（逗号分隔，如 `WARNING,ERROR`）、`event`（事件名包含匹配）、
`keyword`（整行包含匹配）。响应：`{name, scanned, returned, entries[]}`，
每条含 `ts`、`level`、`event`、`fields`。错误：`400`（文件名不合法）、`401`、`404`、`503`。

## 25. `DELETE /api/admin/logs/{name}` · 日志（管理）

删除单个日志文件；正在写入的当天文件会先关闭再删。
响应：`{ok, name, deleted}`。错误：`400`、`401`、`404`、`409`（文件被占用）、`503`。

## 26. `DELETE /api/admin/logs` · 日志（管理）

清空全部日志文件。响应：`{ok, deleted}`。错误：`401`、`503`。

## 27. `GET /api/campus/{section}` · 校园内容（公开）

`section` 仅支持 `quick`（校园速查）和 `life`（校园生活）。返回当前栏目版本及按展示顺序排列的分类和条目，例如：

```json
{
  "revision": "8bbc7c49170a40f0988aba2aebe070f1",
  "categories": [{
    "id": "phone", "name": "常用电话", "description": "号码仅作示例。",
    "items": [{
      "id": "phone-teaching", "title": "教务咨询", "location": "教学服务中心（示例）",
      "content": "电话：0771-XXXXXXX。", "is_sample": true
    }]
  }]
}
```

首次读取某栏目时从 `kb/campus_samples.json` 初始化，所有初始条目均为示例（`is_sample=true`），非正式校方信息。内容独立保存到 SQLite（默认 `data/campus.sqlite3`，可用 `CAMPUS_DB_PATH` 指定），不接入问答或工具。

## 28. `PUT /api/admin/campus/{section}` · 校园内容（管理）

需 `X-Admin-Token`。请求体为上节完整结构，必须带回读取该栏目时的 `revision`。按数组顺序替换整个栏目，未提交的分类或条目会删除；空数组表示清空，不会自动恢复示例。成功返回 `200` 和保存后的完整结构（含新 `revision`）。两个栏目独立更新。

所有字段必传，不接收额外字段；字符串去首尾空白后校验。`revision` 为 1 至 128 字符的不透明版本号；每栏至多 50 个分类，每分类至多 100 条。两种 `id` 均为 1 至 64 位英文字母、数字、下划线或短横线，分类 ID 和条目 ID 分别在整个栏目内唯一。`name` 1 至 50 字符，`description` 至多 300，`title` 1 至 100，`location` 至多 200，`content` 1 至 5000；`is_sample` 必须是布尔值。

错误：`401` 令牌缺失或无效；`503` 未配置管理口令；`422` 栏目名或数据校验失败；`409` 版本冲突，未写入，需重新 GET 并核对变更后再提交。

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
