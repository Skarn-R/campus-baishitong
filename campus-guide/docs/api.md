# 校园百事通 · 接口契约

已实现公开文档列表、历史引用、知识库管理、检索、问答、办事向导、天气、通知、反馈和评测等接口。`/api/ask` 支持 SSE 与消融评测。校历、电话及空教室工具因数据源待确认，返回 `501`。路径和操作由 `tests/test_api_routers.py` 检查。

| 路由模块 | 业务域 | 本章节 |
|---|---|---|
| `routers/search.py` | 检索 | 1 |
| `routers/ask.py` | 问答 | 2 |
| `routers/tools.py` | 工具 | 3 |
| `routers/ops.py` | 运维 | 4、5、8 |
| `routers/kb.py` | 公开文档和引用 | 6、知识库管理接口 |
| `routers/kb_admin.py` | 知识库发布、任务和索引 | 知识库管理接口 |
| `routers/auth.py` | 管理认证 | 7、9 |
| `routers/notices.py` | 通知 | 10—14 |
| `routers/sop_admin.py` | 事项管理 | 15 |
| `routers/sop.py` | 办事向导 | 15 |
| `routers/eval.py` | 评测 | 16 |
| `routers/logs.py` | 日志管理 | 17—20 |
| `routers/campus.py` | 校园内容 | 21、22 |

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
| `structured` | bool | 否 | 默认 false。智能逐句 SSE 启用表格和澄清事件，最终文本仍可独立读取 |
| `context` | object | 否 | 追问上下文，含 `active_topic`、可选 `active_matter_id` 和 `recent_turns`。近期每轮含 `query`、`topic`，服务端默认截取最近 3 轮和合计 1500 字符。仅用于理解问题，`pending_field` 为待补条件名，`clarification_count` 为连续追问次数（0 至 2） |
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
| `generation_source` | enum | `llm`、`extractive`、`direct` 或 `none`；显式标记模型生成、抽取式兜底、直接整理或直答或未调用生成器 |
| `profile` | string | 实际处理策略 |
| `planner_source` | enum | `rule`、`llm` 或 `none`，表示规划来源 |
| `retrieval_rounds` | int | 首轮实际检索的任务数加补查任务次数，不含底层各表达的独立召回 |
| `model_calls` | int | 模型逻辑调用数，智能问答最多 4 次，网络重试另计 |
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

分项新增 `answer_type`、`summary`、`items`、`conditions`、`time_notice`、`clarification`、`pending_field` 和 `clarification_count`。表格行含 name、hours、location、citation。未请求字段为 null，原文未列明为留空。引用编号仍指向顶层 citations。用户条件只用于理解和计算，不能替代制度依据。

普通请求和流式最终响应共享业务状态。缺少模型配置、连接失败或模型超时返回 `unavailable`，由用户选择重试或手动检索。模型规划格式有误且规则无法可靠拆分时返回 `clarify`。仅部分事项有依据时分别展示。请求为空返回 400，字段格式或长度错误返回 422，问答限流返回 429。

### 兼容问答

未配置 DeepSeek Key 时自动走抽取式回答。
检索无命中或最高分低于 `REFUSE_SCORE`（默认 0.15）时，回答会说明暂未查到相关规定，`citations` 为空；有弱命中时还会通过 `followups` 提供澄清建议。

对于明确的并列提问，各子问题分别检索，过滤低于 `REFUSE_SCORE` 的块后轮流取材，按 `chunk_id` 去重。按任务轮流分配可用证据；可共享同一块，缺少证据时不拿其他事项的材料补答。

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
| `table_start` | {task_id, summary} | 开始展示原文清单 |
| `table_row` | {task_id, row, citation} | 一条带原文引用的记录 |
| `table_end` | {task_id} | 该清单已传输完毕 |
| `clarification` | {task_id, question} | 当前待补信息，以 section_done 和 final 为准 |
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

## 6. `GET /api/docs` · 知识层

公开返回有效文档，原始文件名和后台异常详情由管理员接口提供。

| 字段 | 类型 | 说明 |
|---|---|---|
| `docs[]` | array | `{doc_id, title, file, original_file, dept, pages, chunks, effective_date, status, audience, superseded_by, uploaded_at}` |
| `chunks` | int | 总块数 |
| `built_at` | string \| null | 最近构建时间 |
| `errors[]` | array | 解析失败文件与原因 |

错误：正常返回 `200`；知识库为空时 `docs` 为空数组。

## 7. `POST /api/admin/login` · 横切·安全

请求：`{password}`。响应：`{token, expires_in}`。
错误：`401`（口令错误）、`503`（未配置管理员口令）。登录优先校验 `ADMIN_PASSWORD_HASH`，否则使用 `ADMIN_PASSWORD`；管理接口要求至少配置其中一个。

## 8. `GET /api/health` · 横切·评测运维

响应：`{status: "ok", version}`。状态码：`200`。

## 9. `POST /api/admin/logout` · 横切·安全

请求头：`X-Admin-Token`。响应：`{ok}`。错误：`401`、`503`。

## 10. `GET /api/notices` · 通知（对外）

查询参数：`category`（教务/后勤/财务/学工/其他，可选）、`limit`（默认 20，最大 100）。
只返回“上线”且未过期的通知，置顶在前，其次按发布时间从新到旧。

响应：`{notices[]}`，每条含 `notice_id`、`title`、`content`、`dept`、`category`、`pinned`、
`publish_at`、`expires_at`、`doc_id`、`doc_title`、`link`、`source`（手动/自动）、`state`。

## 11. `GET /api/admin/notices` · 通知（管理）

返回全部通知，含“已下线”“已过期”（`state` 区分）。错误：`401`、`503`。

## 12. `POST /api/admin/notices` · 通知（管理）

请求：`{title, content, dept?, category?, pinned?, expires_at?, doc_id?, link?}`。
`title` 必填且 60 字内，`content` 必填，`category` 须为 教务/后勤/财务/学工/其他（默认其他），
`expires_at` 为 `YYYY-MM-DD`，`doc_id` 必须存在于知识库。响应：`NoticeInfo`。
错误：`400`、`401`、`503`。

## 13. `PUT /api/admin/notices/{notice_id}` · 通知（管理）

只传需要修改的字段，另可传 `status: "上线" | "已下线"` 上下线。`expires_at` 传空字符串表示清除截止日期。
错误：`400`、`401`、`404`、`503`。

## 14. `DELETE /api/admin/notices/{notice_id}` · 通知（管理）

响应：`{ok, notice_id}`。错误：`401`、`404`、`503`。

### 自动通知

文档变动后由知识库后台按事件 ID 投递通知。自动通知按发布部门推测分类，无法推断时使用“其他”。

| 事件 | 通知标题 | 说明 |
|---|---|---|
| 入库完成 | 【新文档发布】标题 | 新文档生效 |
| 旧版被替代 | 【版本更新】标题 | 替代时只发这一条，不再同时发“新文档发布” |
| 文档被禁用 | 【文档失效】标题 | 禁用后不再用于回答 |

通知数据存于 `data/notices.json`（不提交 Git）。

## 15. 办事向导和事项管理

### 公开办理

- `GET /api/matters` 仅列出已发布事项，包含 id、name、description、aliases、step_count。空目录返回空数组。
- `POST /api/sop/start` 提交 `{matter_id}`。服务端分配 session_id 和 session_token。后续路径以 `/api/sop/{session_id}` 为前缀，请求头必须带 `X-Guide-Token`。旧版无令牌客户端需同步升级。
- `GET` 会话本身返回当前步骤、已填条件、状态和 revision，查询不续期。
- `POST /step` 传 `{session_id, revision, step_id, action, value}`。answer 携带当前步骤 ID，普通值用字符串，多选用字符串数组。其他动作有 back、restart、cancel、regenerate。最后一步返回 ready 和 generation_id。
- `POST /generate` 传 `{generation_id}`，按智能问答逐句模式返回 SSE。重复生成或修订冲突返回 409。停止生成沿用问答取消凭证和 `POST /api/ask/{request_id}/cancel`。重新生成前先提交 regenerate。
- `POST /cancel` 结束办理。无效令牌、已删除或过期会话返回 404。

### 后台事项

前缀 `/api/admin/sop/matters`，使用 X-Admin-Token。GET 列表，POST 创建草稿（201）。配置包含 name、description、aliases、steps、question_goal、search_keywords、sort_order。

| 相对路径 | 方法 | 请求 |
| --- | --- | --- |
| `/{matter_id}` | GET | 读取详情及修订号 |
| `/{matter_id}` | PUT | `{revision, config}` 完整替换 |
| `/{matter_id}/publish`、`/{matter_id}/disable` | POST | `{revision}` 发布或下架 |
| `/{matter_id}` | DELETE | 查询参数 confirm 等于事项 ID，并传 revision |

状态为 draft、published、disabled。步骤约束见[向导说明](guide.md)。

## 16. `GET /api/eval/summary` · 横切·评测运维

读取 `eval/results/<YYYYMMDD_HHMMSS>/summary.json`（由 `eval/run_eval.py` 按批次生成）。
可选查询参数 `run` 指定批次；省略时返回最新一批。没有时间目录时回退到旧的扁平
`eval/results/summary.json`。任何结果都不存在时仍返回 200，`available=false`；
指定了不存在的批次返回 `404`。

字段：`available`、`run_id`、`available_runs[]`（按时间倒序）、`generated_at`、`total_questions`、`run_meta`、
`compare_rag[]`、`compare_recall[]`、`ablation[]`；每组指标含 `mode`、`label`、
`questions`、`answered`、`answer_questions`、`refuse_questions`、`cite_hit_rate`、
`answer_correct_rate`、`refuse_correct_rate`、`citation_pass_rate`、`avg_latency_ms`、
`p50_latency_ms`、`p95_latency_ms`、`request_errors`、`degraded_answers`。`citation_pass_rate` 在 `no_cite` 无引用要求组为 `null`；错误请求不计入质量率和延迟，降级数只统计成功响应。没有对应题型的比率不作为结论（看板显示 `—`）。

## 17. `GET /api/admin/logs` · 日志（管理）

返回日志目录概况与按日文件列表。需 `X-Admin-Token`。
字段：`directory`、`retention_days`、`total_size_bytes`、`file_count`、
`files[]`（`name`、`date`、`size_bytes`、`lines`，按日期倒序）。错误：`401`、`503`。

## 18. `GET /api/admin/logs/{name}` · 日志（管理）

读取指定日志文件最近 N 行并筛选。查询参数：`limit`（默认 200，最大 2000）、
`level`（逗号分隔，如 `WARNING,ERROR`）、`event`（事件名包含匹配）、
`keyword`（整行包含匹配）。响应：`{name, scanned, returned, entries[]}`，
每条含 `ts`、`level`、`event`、`fields`。错误：`400`（文件名不合法）、`401`、`404`、`503`。

## 19. `DELETE /api/admin/logs/{name}` · 日志（管理）

删除单个日志文件；正在写入的当天文件会先关闭再删。
响应：`{ok, name, deleted}`。错误：`400`、`401`、`404`、`409`（文件被占用）、`503`。

## 20. `DELETE /api/admin/logs` · 日志（管理）

清空全部日志文件。响应：`{ok, deleted}`。错误：`401`、`503`。

## 21. `GET /api/campus/{section}` · 校园内容（公开）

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

## 22. `PUT /api/admin/campus/{section}` · 校园内容（管理）

需 `X-Admin-Token`。请求体为上节完整结构，必须带回读取该栏目时的 `revision`。按数组顺序替换整个栏目，未提交的分类或条目会删除；空数组表示清空，不会自动恢复示例。成功返回 `200` 和保存后的完整结构（含新 `revision`）。两个栏目独立更新。

所有字段必传，不接收额外字段；字符串去首尾空白后校验。`revision` 为 1 至 128 字符的不透明版本号；每栏至多 50 个分类，每分类至多 100 条。两种 `id` 均为 1 至 64 位英文字母、数字、下划线或短横线，分类 ID 和条目 ID 分别在整个栏目内唯一。`name` 1 至 50 字符，`description` 至多 300，`title` 1 至 100，`location` 至多 200，`content` 1 至 5000；`is_sample` 必须是布尔值。

错误：`401` 令牌缺失或无效；`503` 未配置管理口令；`422` 栏目名或数据校验失败；`409` 版本冲突，未写入，需重新 GET 并核对变更后再提交。

## 知识库管理接口

以下路径使用前缀 `/api/admin/kb`，均校验 `X-Admin-Token`。`doc_id` 指文档版本 ID，`document_id` 指逻辑文档 ID。单项异步任务返回 `202` 及 `{task_id}`。

批量发布使用以下相对路径，返回批次标识、状态、逐状态 counts 和明细 items（列表只返回批次摘要）。

| 方法及路径 | 内容 |
| --- | --- |
| `POST /publication-batches/preview` | `{request_id, mode:"selected", version_ids}` 或 `{request_id, mode:"filtered", filters:{query,status}, excluded_ids}`。同一请求标识只能复用原范围 |
| `POST /publication-batches/{batch_id}/submit` | `{confirm:true}`，返回 202 和批次报告。重复提交不会重复排队 |
| `GET /publication-batches` | 读取 batches 列表 |
| `GET /publication-batches/{batch_id}` | 刷新明细、原因和任务状态 |

预检 precheck_status 为 eligible、review 或 skipped。批次状态为 preview、running 或 finished。失败项沿用任务重试接口。

上传仅需 `file`（PDF、DOCX、TXT、Markdown）。可选字段为 `dept`、`effective_date`、`expiration_date`、`title`、`audience`（逗号分隔）、`source_url`。日期使用 YYYY-MM-DD，失效日当天即不可用。手动指定的属性优先保留，省略字段由解析任务逐份识别。旧客户端可以继续传入部门和生效日。

| 方法 | 路径 | 请求和用途 |
|---|---|---|
| GET | `/overview` | 文档状态、存储、有效知识块及任务统计 |
| GET | `/documents` | 可用 `query`、`status`、`limit`、`offset` 筛选，返回 `{documents,total}` |
| POST | `/documents` | 接收 multipart/form-data，返回 `{version_id,task_id,duplicate}` |
| GET | `/documents/{doc_id}` | 基本信息、处理版本、制度版本、操作记录、识别结果和校验信息。查询参数 `processing` 可选择本文件的处理版本 |
| PATCH | `/documents/{doc_id}` | 必填当前 `revision`，按需提交 `title`、`department`、`effective_date`、`expiration_date`、`audience`、`version_label`、`source_url`。可用 `confirm_processing` 指定已核对的处理版本 ID |
| GET | `/documents/{doc_id}/file` | 附件下载 |
| GET | `/documents/{doc_id}/blocks` | 分页查看解析结构，可指定 `processing` |
| GET | `/documents/{doc_id}/chunks` | 分页查看知识块，可指定 `processing` |
| POST | `/documents/{doc_id}/publish` | 提交 `{processing_id,revision}`，可选 `replaces`。确认当前值及所选处理版本的冲突时提交布尔值 `confirm_metadata=true` |
| POST | `/documents/{doc_id}/reparse` | 创建新的处理版本 |
| POST | `/documents/{doc_id}/rechunk` | 根据 `{processing_id}` 对已有结构重新切块，生成新处理版本 |
| POST | `/documents/{doc_id}/disable` | 停止使用，保留历史处理版本 |
| DELETE | `/documents/{doc_id}` | 移入回收站 |
| POST | `/trash/{doc_id}/restore` | 恢复到可继续管理的状态 |
| DELETE | `/trash/{doc_id}/purge` | 确认彻底清理，查询参数 `confirm` 必须与 ID 一致 |
| GET | `/tasks` | 分页查询任务，包括执行状态、阶段、数量和结果 |
| GET | `/tasks/{task_id}` | 查询单个任务 |
| POST | `/tasks/{task_id}/retry` | 重试失败或取消的任务 |
| POST | `/tasks/{task_id}/cancel` | 请求取消可安全中断的任务 |
| GET | `/indexes/status` | 当前索引、配置及代际记录 |
| POST | `/indexes/rebuild` | 查询参数 `mode=full` 或 `incremental` |
| POST | `/indexes/check` | 根据 SQLite 语料检查向量记录是否齐全 |

详情的 `metadata_extraction` 包含 `title`、`department`、`publish_date`、`effective_date`、`expiration_date` 以及 `warnings` 和 `requires_confirmation`。每项提供 `value`、`source`、`confidence`、`reason` 和 `candidates`。候选的 `block_index` 从 0 开始，PDF 的 `page` 从 1 开始。尚未解析或旧处理版本无记录时返回 `null`。

`metadata_extraction.title` 是标题建议，文档的 `title` 是当前采用值。来源 `extracted` 表示文头明示，`derived` 表示根据开头正文推断，`filename` 表示采用文件名。旧识别记录缺少标题时返回空建议。

`publish_date` 是原文发布日期，旧规则缺少此字段时返回空建议。文档版本的 `published_at` 仍记录后台发布操作时间。若 `effective_date.source` 为 `publication`，该日期仅供管理端暂用，不向公开接口提供为正式生效日。调用 `POST /documents/{doc_id}/reparse` 可按新规则处理旧稿，任务完成后应重新读取详情及修订号。

文档列表和详情提供当前采用的 `metadata_sources` 与动态计算的 `metadata_validation`。后者包含 `is_expired`、`issues`、`requires_confirmation`、`can_publish` 和 `can_publish_after_confirmation`。管理员修改属性后需使用最新的 `metadata_revision` 作为 `revision`。省略的字段保留原值，清空失效日传 `null`。无效日期区间返回 422，版本冲突、未完成核对或过期发布返回 409。确认操作不能解除过期限制。异步任务还会再次校验，须查询任务结果。

`GET /api/citations/{chunk_id}` 公开查询已发布过的可查看依据，返回原文、来源位置和状态。彻底删除后只返回文档 ID、知识块 ID 和删除状态。草稿、待生效新内容、回收站内容和未知 ID 返回 `404`。

检索及引用中的 `page` 仍是开始页。新版可选 `page_end`、`article_number`、`version_label` 和 `effective_date`。现有问答模式、流式事件和引用编号保持兼容。

## 内部模块契约

| 模块 | 函数/方法 | 输入 | 输出 |
|---|---|---|---|
| `kb.structure` | `parse_structure(path)` | 原件路径 | `ParsedDocument` |
| `kb.structured_chunks` | `split_blocks(blocks, target, maximum, overlap)` | 结构块、切块尺寸 | `list[StructuredChunk]` |
| `retrieval.hybrid` | `HybridRetriever.search(query, top_k, filters)` | 查询、条数、过滤 | `list[SearchHit]` |
| `retrieval.rerank` | `Reranker.score(query, candidates)` | 查询、候选文本 | `list[float]` |
| `retrieval.cite` | `verify_citations(answer, citations)` | 答案、引用原文 | `list[CitationProblem]` |
| `agent.router` | `IntentRouter.route(query)` | 查询 | `RouteResult` |
| `agent.generate` | `AnswerGenerator.generate(query, chunks)` | 查询、知识块 | `GenerationResult` |
| `agent.session` | `SessionState.advance(action, value, step_id)` | 当前会话及步骤 | 更新会话状态 |
| `agent.tools` | `call_tool(name, params, timeout)` | 工具名、参数、超时 | `ToolResult` |
| `agent.knowledge.service` | `submit(name, stream, metadata)` | 原件流和文档元数据 | 草稿版本、任务和重复提示 |
| `agent.knowledge.service` | `search(query, top_k, filters, mode)` | 查询、范围和检索模式 | 当前有效的知识块 |
| `kb.repositories` | `historical_citation(db, chunk_id)` | 数据库和旧引用 ID | 可查看的出处或删除状态 |
