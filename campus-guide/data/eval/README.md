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
