# 评测集字段契约

评测集基于项目内 3 篇示例文档（16 个知识块）构建，属于**基线评测集**；
正式校园资料到位后需重新出题并扩充到 150 题。

## 文件位置

`data/eval/questions.csv`

## 当前规模

共 30 题：`single_hop` 10、`cross_doc` 6、`procedure` 8、`refuse` 6。

## 列定义

| 列名 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `question_id` | string | 是 | 题目唯一标识，如 `q001` |
| `question` | string | 是 | 用户原始问法 |
| `answer` | string | 是 | 标准答案；`refuse` 题留空 |
| `source_doc_id` | string | 是 | 标准出处文档 ID；`refuse` 题留空 |
| `source_page` | int | 否 | 标准出处页码；txt 文档无页码时留空 |
| `question_type` | enum | 是 | `single_hop` / `cross_doc` / `procedure` / `refuse` |
| `allow_refuse` | bool | 是 | 是否允许回答“不知道”；`refuse` 题为 `true` |
| `difficulty` | enum | 是 | `easy` / `medium` / `hard` |
| `matter_id` | string | 否 | 办事事项 ID，非事项题留空 |

## 说明

- `question_type` 与 `allow_refuse` 的取值一旦冻结，评测脚本与看板都依赖它们。
- `cross_doc` 题在 `source_doc_id` 只填**主文档**；跨文档内容由标准答案文本覆盖，
  评测时按主文档计算出处命中率。
- `refuse` 题的标准答案是“应当拒答”，因此 `answer` 与 `source_doc_id` 留空。
- 判定为纯规则指标，阈值见 `eval/run_eval.py`。


## 双模式同题对照

在 `campus-guide/` 启动后端后运行 `python -m eval.run_comparison`。先试跑可加 `--limit 3`，默认串行，可用 `--workers 1` 至 `--workers 4` 调整。智能问答会产生模型用量。建议评测期间保持知识库快照、模型与检索参数稳定。

[对照题库](../../eval/comparison_questions.json) 共 60 组场景，涵盖单事项 10、口语表达 10、多事项 10、跨文档 8、连续追问 8、部分有据 6、无依据 5、需求澄清 3。每题含 `id`、`category`、`question` 和 `parts`。每项用 `anchors` 定位，`points` 的每组给出等价表述，`titles` 指定预期来源。拒答和澄清分别使用 `refuse`、`clarify`。追问题用 `context` 模拟上一轮主题，实际连续点击由页面测试覆盖。

每题分别走资料检索和智能问答。检索评估正分候选的目标文档覆盖和耗时，问答还检查实际引用、各项要点、拒答和澄清。指标受同义词标注及段落定位影响，需人工复核。评测记录首个进度事件、首个 SSE 正文片段（`delta`）、检索耗时和总耗时。智能问答记录逻辑模型调用数、工具调用数（`tool_trace` 长度）和包含网络重试的上游请求数。追问题用 `context` 构造一轮历史。异常（含模型不可用和中断）单列，异常率较高的批次用于诊断。

每次运行写入独立的 `eval/results/comparison/<时间>/`，含原始响应 `responses.jsonl`、逐题结果 `per_question.csv`、汇总 `summary.json`、运行信息 `run_meta.json` 和报告 `report.md`。`eval/run_eval.py` 的结果与看板读取各自的历史数据。

报告同时列出全部题目中达标的题数和排除异常后的达标率。汇总按类别保留分项达标、分项来源匹配和应拒答项正确率的分子与分母。没有适用样本时比率为 `null`。定向复测可使用 `python -m eval.run_comparison --ids c21 c46`，不能同时传入 `--limit`。定向结果只能说明所选题目的表现。
