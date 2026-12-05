# 评测集字段契约

骨架阶段不提交任何题目数据，只约定列名与取值范围。

## 文件位置

`data/eval/questions.csv`

## 列定义

| 列名 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `question_id` | string | 是 | 题目唯一标识 |
| `question` | string | 是 | 用户原始问法 |
| `answer` | string | 是 | 标准答案 |
| `source_doc_id` | string | 是 | 标准出处文档 ID |
| `source_page` | int | 否 | 标准出处页码；无页码时留空 |
| `question_type` | enum | 是 | `single_hop` / `cross_doc` / `procedure` / `refuse` |
| `allow_refuse` | bool | 是 | 是否允许回答“不知道” |

## 说明

- 四类题的比例与题量见需求文档 4.5。
- `question_type` 与 `allow_refuse` 的取值一旦冻结，评测脚本与看板都依赖它们。
- TODO(待确认): 是否需要增加 `difficulty`、`matter_id` 等列，见 TODO.md 第 10 项。
