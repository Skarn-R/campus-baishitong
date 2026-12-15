"""向导的检索任务由已确认的事项和条件确定，无需再次调用模型规划。"""
from pathlib import Path

import config
from agent.query_planner import QueryTask, requested_fields

PROMPT = (Path(__file__).resolve().parents[2] / "prompts/guide_generation.txt").read_text(encoding="utf-8")


def guide_task(name: str, goal: str, keywords: list[str], conditions: dict[str, str]) -> QueryTask:
    # 单条检索表达有长度上限。完整条件和目标另交给生成器，不随检索词截断。
    terms = " ".join(keywords)
    answers = " ".join(conditions.values())
    queries = [f"{name} {terms[:20]} {answers[:18]}".strip(), f"{name} {goal}", *keywords, name]
    unique = list(dict.fromkeys(q[:100] for q in queries))
    fields = requested_fields(goal)
    return QueryTask(topic=name, search_queries=unique[:config.smart_max_queries()],
                     requested_fields=fields or ["procedure"])
