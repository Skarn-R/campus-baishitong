"""单机知识库任务执行器。"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from logging import getLogger
from threading import Event, Thread

from kb.tasks import KnowledgeTask, TaskCancelled, TaskQueue

logger = getLogger("campus_guide")
Handler = Callable[[KnowledgeTask], None]


class TaskWorker:
    def __init__(
        self, queue: TaskQueue, handlers: Mapping[str, Handler], idle: Callable[[], None] | None = None,
    ) -> None:
        self.queue = queue
        self.handlers = handlers
        self.idle = idle
        self._stop = Event()
        self._wake = Event()
        self._thread = Thread(target=self._run, name="knowledge-worker")

    def start(self) -> None:
        self.queue.recover()
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def close(self) -> None:
        self._stop.set()
        self.wake()
        if self._thread.ident is not None:
            self._thread.join()

    def run_one(self, task_id: str | None = None) -> bool:
        task = self.queue.claim(task_id)
        if task is None:
            return False
        try:
            self.handlers[task.kind](task)
            if self.queue.get(task.id)["status"] != "completed":
                raise RuntimeError("任务处理器未提交完成状态")
        except TaskCancelled:
            self.queue.finish_error(task.id, "CANCELLED", "任务已取消", cancelled=True)
        except (ValueError, FileNotFoundError) as exc:
            self.queue.finish_error(task.id, "INVALID_DOCUMENT", str(exc))
        except Exception:
            logger.exception("知识库任务执行失败，任务 ID %s", task.id)
            self.queue.finish_error(task.id, "TASK_FAILED", "知识库任务失败，详情见后端日志")
        return True

    def _run(self) -> None:
        while not self._stop.is_set():
            if self.idle:
                try:
                    self.idle()
                except Exception:
                    logger.exception("知识库定时维护或通知投递失败")
            try:
                if self.run_one():
                    continue
            except Exception:
                logger.exception("知识库任务队列暂不可用")
            self._wake.wait(1)
            self._wake.clear()
