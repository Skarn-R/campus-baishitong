"""管理智能问答的异步 HTTP 连接和受控的同步检索。"""
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import aclosing, asynccontextmanager
from typing import ParamSpec, TypeVar

import httpx

import config
from agent.llm import ChatMessage, DeepSeekClient, LLMClient, open_async_pool
from agent.llm_guard import CallMetrics, RetryNotice, remaining

T = TypeVar("T")
P = ParamSpec("P")


class SmartRuntime:
    def __init__(self) -> None:
        self.pool = open_async_pool()
        workers = config.smart_retrieval_workers()
        self._local_slots = asyncio.Semaphore(workers)
        self._executor = ThreadPoolExecutor(
            max_workers=workers, thread_name_prefix="smart-retrieval",
        )

    async def run_local(self, deadline: float, func: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        async with asyncio.timeout(remaining(deadline)):
            await self._local_slots.acquire()
            loop = asyncio.get_running_loop()
            try:
                running = self._executor.submit(func, *args, **kwargs)
            except RuntimeError:
                self._local_slots.release()
                raise
            # 等到同步工作实际结束后再释放容量，取消 HTTP 请求不会超量提交。
            running.add_done_callback(lambda _: loop.call_soon_threadsafe(self._local_slots.release))
            return await asyncio.wrap_future(running)

    async def close(self) -> None:
        await self.pool.aclose()
        await asyncio.to_thread(self._executor.shutdown, cancel_futures=True)


@asynccontextmanager
async def smart_runtime(runtime: SmartRuntime | None) -> AsyncGenerator[SmartRuntime, None]:
    if runtime is not None:
        yield runtime
        return
    fallback = SmartRuntime()
    try:
        yield fallback
    finally:
        await fallback.close()


async def model_text(
    llm: LLMClient, pool: httpx.AsyncClient, messages: list[ChatMessage], temperature: float, *,
    stream: bool, deadline: float, metrics: CallMetrics, on_retry: RetryNotice | None,
) -> AsyncGenerator[str, None]:
    if isinstance(llm, DeepSeekClient):
        async with aclosing(llm.request_async(
            pool, messages, temperature, stream=stream, deadline=deadline, metrics=metrics, on_retry=on_retry,
        )) as pieces:
            async for piece in pieces:
                yield piece
        return
    # 兼容原有同步适配器。生产使用的 DeepSeek 客户端走上面的可取消 HTTP 路径。
    if not stream:
        async with asyncio.timeout(remaining(deadline)):
            yield await asyncio.to_thread(llm.chat, messages, temperature)
        return
    pieces = llm.chat_stream(messages, temperature)
    while True:
        async with asyncio.timeout(remaining(deadline)):
            piece = await asyncio.to_thread(next, pieces, None)
        if piece is None:
            return
        yield piece
