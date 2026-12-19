# 智能问答维护说明

问答是工具调用式检索 Agent，实现位于 `agent/qa/`。模型自行决定是否检索、读取全文或向用户澄清，所有制度事实只来自本轮工具结果。请求只有 `query`、`history`、`stream` 三个业务字段，接口见[接口契约](api.md)。

## 架构

```text
web/chat.py ──HTTP/SSE──▶ routers/ask.py ──▶ agent/qa/engine.py
                                               ├─ guard.py     隐私与违规拦截
                                               ├─ history.py   历史规范化与截断
                                               ├─ tools.py     search_policy / read_document / ask_user
                                               ├─ evidence.py  证据簿，全轮统一编号
                                               ├─ stream.py    逐句切分与尾注解析
                                               └─ retrieval/cite.py  轻量核验
```

单轮流程：

1. guard：拦截个人敏感信息和明显越界输入，返回 `route=invalid`。问候不做规则化，由模型直接回答。
2. 消息组装：`prompts/qa_system.txt`、已发布事项目录（ID 与名称）、规范化历史、当前问题。
3. Agent 循环：每次模型调用流式请求并携带工具定义。非强制轮次的正文先缓冲，只有本轮已检索到证据且出现 `[n]` 引用时才提前流式推送；否则缓冲到本次调用结束，有工具调用就丢弃前导语并执行工具，没有则把缓冲作为答案推送（闲聊或很短的回答）。提前推送后才收到工具调用时忽略并记日志。强制作答轮（无工具）直接流式推送。
4. 逐句核验推送：`SentenceStream` 在句号、问叹号和换行处切句（不在 `[n]` 中间切，表格行和列表项按行），每句核验后作为 `delta` 推送。同时剥离 `【追问】`、`【向导】` 尾注：标记在行首或行中均可识别，行中时标记前的部分按正文处理；流式逐字到达时，可能构成标记前缀的行尾字符（如单独的“【”）暂缓切分。
5. 收尾：对引用做 `live()` 复核（资料已失效的句子标注“资料已变更”，复核未能完成时只在 `confidence.reason` 写“未完成出处复核”），生成 `final`。截止时间已过或收尾异常时，已有句子则返回 `interrupted` 并保留内容，没有则返回 `unavailable`，不向路由层抛异常。

SSE 事件：`meta`、`progress`、`delta`、`clarification`、`final`，以及等待期间的心跳。收到 `final` 时以最终响应为准。

## 工具与限额

| 工具 | 参数 | 行为 |
|---|---|---|
| `search_policy` | `query`（≤100 字）、`top_k`（默认 8，≤10） | 调检索服务，按 `refuse_score` 过滤并清洗，结果交证据簿编号，单条原文 ≤600 字，总长 ≤6000 字 |
| `read_document` | `ref`（证据编号）、`scope`（neighbors / section / document） | 以该证据所在文档调用阅读器展开，新增块入账编号 |
| `ask_user` | `question`、`options`（≤5） | 终止循环，状态为 `clarify` |

同一查询重复调用返回缓存提示；单轮最多 6 次工具执行；工具异常以文本返回模型，不抛出。参数经 Pydantic 校验，模型没有写库、读文件或外部访问能力。

## 证据编号

`EvidenceBook` 按 chunk_id 去重，编号从 1 起全轮递增，上限 `QA_MAX_EVIDENCE`（40）块。编号只来自本轮工具结果，历史回答中的编号和内容无法成为证据。每个事实句末标 `[n]`。

## 多轮历史

- 前端携带最近 `CHAT_CONTEXT_TURNS`（默认 4）轮、合计不超过 `CHAT_CONTEXT_MAX_CHARS`（默认 3000）字符的 `history`，后端无状态。
- 服务端再次截断：助手内容去掉 `[n]` 与尾注，每条不超过 400 字。
- 系统提示声明历史仅用于理解指代和条件，制度事实必须重新检索。
- 澄清上限：历史末尾已连续两次 `status=clarify`，或用户明确表示不要再问（“直接回答”“直接说”“直接告诉”“别问了”“不用问”“都可以”“随便”“不清楚”“不知道”）时，不再提供 `ask_user`。历史中命中 guard 的用户轮及其后的助手轮会被丢弃，不再发给模型。
- 切换到资料检索不使用问答历史。

## 轻量核验

`retrieval/cite.py` 的 `check_sentence` 只做标注，不删句：

- 引用编号必须存在于证据簿，非法编号剔除并标注。
- 句中数字与单位必须出现在所引原文的并集中；比较前去掉千分位逗号，日期统一为“年月日”并去前导零。
- 含数字或日期但没有引用的句子标为未核验。
- 无事实内容的衔接句和寒暄放行。

未通过的句子保留并显示“请核对原文”，同时进入响应的 `problems`。

## 预算与降级

- 每轮最多 `QA_MAX_MODEL_CALLS`（4）次模型调用，总时限 `QA_TOTAL_TIMEOUT`（60 秒）。
- 达到最后一次调用，或剩余时间不足 `QA_FORCE_ANSWER_SECONDS`（20 秒）时，使用 `tool_choice="none"` 强制基于已有材料作答。
- 模型不支持工具（HTTP 400 且与 tools 相关）时降级为预检索：用原问题执行一次 `search_policy`，再禁用工具作答。向导使用同一模式。
- 网络重试仅在上游输出有效内容前发生，读超时和开始生成后的断流不重放。

## 结果状态

| `result_status` | 含义 |
|---|---|
| `answered` | 有引用且全部句子核验通过 |
| `partial` | 存在未核验或资料已变更的句子 |
| `clarify` | 以 `clarification` 返回问题和选项，等待用户补充 |
| `refused` | 没有相关证据或回答为“没查到” |
| `unavailable` | 首句输出前模型失败或超时，前端提示手动切换资料检索 |
| `interrupted` | 已推送部分内容后取消或中断，保留已推送内容 |

响应还含 `model_calls`、`model_attempts`、`tool_trace`（每项为工具名与查询）及 `timings_ms`（含 `first_delta_ms`、`total_ms`）。

## 办事向导

向导由 `agent/sop/generation.py` 产出 `GuideSpec`，引擎先按事项关键词预执行 `search_policy`，仅开放 `read_document`，最多两次模型调用，并追加 `prompts/guide_generation.txt`，时限沿用 `ASK_TOTAL_TIMEOUT`。详见[向导说明](guide.md)。

## 配置项

| 配置 | 默认值 | 作用 |
|---|---:|---|
| `QA_TOTAL_TIMEOUT` | 60 秒 | 单轮总时限 |
| `QA_MAX_MODEL_CALLS` | 4 | 单轮模型调用上限 |
| `QA_MAX_EVIDENCE` | 40 | 证据簿块数上限 |
| `QA_FORCE_ANSWER_SECONDS` | 20 秒 | 剩余时间不足时强制作答 |
| `CHAT_CONTEXT_TURNS`、`CHAT_CONTEXT_MAX_CHARS` | 4、3000 | 前端携带历史的轮数和字符数 |

连接、首字、空闲超时及并发额度见[架构说明](architecture.md)。

## 测试与评测

在主项目目录运行：

```bat
.venv\Scripts\python.exe -m pytest tests/test_qa_units.py tests/test_qa_engine.py tests/test_ask_stream_http.py tests/test_chat_ui.py -q
.venv\Scripts\python.exe -m pytest -q
```

测试使用隔离数据和脚本化的假模型。修改证据编号、核验或状态时同步检查 `tests/test_reading.py` 与 `tests/test_sop_generation.py`。

评测只经 HTTP 访问后端，需先启动后端：

- `python -m eval.run_eval --limit 5`：30 题基线，对照 `search`（`/api/search`）与 `qa`（`/api/ask`），报告含模型调用数、工具调用数和首句耗时。
- `python -m eval.run_comparison --limit 3`：60 题同题对照，结果写入 `eval/results/comparison/`。
- `python -m eval.run_special`：专项题，按简易与专项两种口径评分。
- `python -m eval.run_reasoning`：默认只列 100 道样题；加 `--limit 4` 才请求后端，会产生真实模型用量，包含个人信息的记录不得提交。

评测题没有固定校规答案，需按评测当日生效文档人工复核。核对模型调用数不超过 4、耗时不超过 60 秒、引用编号有效。
