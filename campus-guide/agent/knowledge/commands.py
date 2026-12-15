"""后端停机时重建已发布语料的索引。"""
from __future__ import annotations

from typing import Any

import config
from agent.knowledge.service import KnowledgeService
from kb.database import KnowledgeDatabase
from kb.repositories import indexable_chunks


def rebuild_offline(mode: str, *, dry_run: bool = False) -> dict[str, Any]:
    database = KnowledgeDatabase(config.kb_database_path())
    if dry_run and not database.path.is_file():
        raise ValueError("知识库尚未初始化，请先启动后端")
    with database.owner():
        service = KnowledgeService.from_config(database=database)
        try:
            with database.connection() as db:
                rows = indexable_chunks(db)
            result = {"docs": len({row["doc_id"] for row in rows}), "chunks": len(rows)}
            if dry_run:
                return {**result, "status": "dry-run"}
            service.prepare_startup(queue_initial_index=False)
            service.queue.recover()
            task_id = service.submit_job("index", None, {"mode": mode})
            # 维护命令只执行本次索引任务，由后端启动流程恢复其他队列任务。
            service.worker.run_one(task_id=task_id)
            task = service.queue.get(task_id)
            return {**result, "status": task["status"], "message": task["message"], "task_id": task_id}
        finally:
            service.close()
