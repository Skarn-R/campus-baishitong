"""全轮共享补查和生成预算，不能在每个事项上分别耗尽额度。"""
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from agent.api.models import AskResponse
from agent.api.smart_runtime import SmartRuntime, model_text
from agent.evidence import TaskEvidence, investigate
from agent.llm_guard import CallMetrics, RetryNotice
from agent.reasoning.coverage import Review, gaps, review_messages
from agent.reasoning.conditions import expired_window

MAX_CALLS = 4
RESERVE_SECONDS = 40
REVIEW_SECONDS = 15


async def supplement(query: str, groups: list[TaskEvidence], state: dict[str, Any], response: AskResponse,
                     runtime: SmartRuntime, deadline: float, metrics: CallMetrics,
                     on_retry: RetryNotice | None) -> AsyncIterator[str]:
    tried = [set(g.task.search_queries) for g in groups]
    while response.model_calls < MAX_CALLS - 1 and any(map(gaps, groups)):
        cutoff = deadline - RESERVE_SECONDS
        if cutoff - time.monotonic() < 2:
            return
        yield "正在核对资料范围和缺失条件"
        response.model_calls += 1
        try:
            raw = "".join([piece async for piece in model_text(
                state["llm"], runtime.pool, review_messages(query, groups), 0.0, stream=False,
                deadline=min(cutoff, time.monotonic() + REVIEW_SECONDS), metrics=metrics, on_retry=on_retry)])
            review = Review.model_validate_json(raw.strip().removeprefix("```json").removesuffix("```").strip())
        except (ValueError, RuntimeError, TimeoutError) as exc:
            logging.getLogger(__name__).warning("证据补查未完成，沿用已核实材料 %s", type(exc).__name__)
            return
        changed = False
        processed = set()
        for action in review.adjustments:
            i = action.task - 1
            if i >= len(groups) or i in processed or not gaps(groups[i]):
                continue
            processed.add(i)
            group = groups[i]
            if action.subject and any(action.subject in h["text"] for h in group.hits[:5]):
                group.subject = action.subject
            preferred = {group.hits[n - 1]["chunk_id"] for n in action.evidence if 1 <= n <= min(5, len(group.hits))}
            if not group.items:
                group.hits.sort(key=lambda h: h["chunk_id"] not in preferred)
            fresh = list(dict.fromkeys(q for q in action.queries if q not in tried[i]))
            if not fresh and any(expired_window(h["text"], h["doc_title"]) for h in group.hits):
                update = f"{group.task.topic} 延期 补办 最新通知"
                if update not in tried[i]:
                    fresh.append(update)
            if not fresh or time.monotonic() >= cutoff:
                continue
            tried[i].update(fresh)
            yield "正在补查相关条款和更新通知"
            task = group.task.model_copy(update={"search_queries": fresh})
            try:
                extra = await runtime.run_local(cutoff, investigate, task, state["service"])
            except TimeoutError:
                return
            response.retrieval_rounds += 1
            known = {h["chunk_id"] for h in group.hits}
            new = [h for h in extra.hits if h["chunk_id"] not in known]
            if not new:
                continue
            changed = True
            if len(extra.items) > len(group.items):
                extra.task = group.task
                extra.subject = group.subject
                extra.clarification_count = group.clarification_count
                groups[i] = extra
            else:
                group.hits[2:2] = new[:8]
                group.missing_amount = group.missing_amount and extra.missing_amount
        if not changed:
            break
