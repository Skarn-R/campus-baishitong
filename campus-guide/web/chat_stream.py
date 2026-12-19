"""后台读取问答事件。页面状态只由 Streamlit 脚本线程更新。"""
from __future__ import annotations

import asyncio
import json
import time
from concurrent.futures import Future
from contextlib import suppress
from queue import Empty, Full, Queue
from threading import Event, Thread
from typing import Any

import httpx

import config


class ChatStream:
    def __init__(self, base_url: str, query: str, history: list[dict[str, Any]] | None, *,
                 guide: dict[str, str] | None = None) -> None:
        self.query = query
        self._guide = guide
        self.started = time.monotonic()
        self.stage = "正在连接问答服务"
        self.answer = ""
        self.citations: dict[int, dict[str, Any]] = {}
        self.unverified: list[dict[str, str]] = []
        self.clarification: dict[str, Any] | None = None
        self.msg_id = ""
        self.final: dict[str, Any] | None = None
        self.error: str | None = None
        self._network_error: str | None = None
        self._sequence = 0
        self._events: Queue[tuple[str, dict[str, Any]]] = Queue(maxsize=32)
        self._stop = Future[None]()
        self._done = Event()
        self._thread = Thread(target=self._run, args=(base_url, history), daemon=True, name="chat-stream")
        self._thread.start()

    def stop(self) -> None:
        if not self._stop.done():
            self._stop.set_result(None)

    def elapsed_ms(self) -> int:
        return round((time.monotonic() - self.started) * 1000)

    def _run(self, base_url: str, history: list[dict[str, Any]] | None) -> None:
        try:
            asyncio.run(self._listen(base_url, history))
        finally:
            self._done.set()

    async def _put(self, event: str, data: dict[str, Any]) -> None:
        while True:
            try:
                self._events.put_nowait((event, data))
                return
            except Full:
                await asyncio.sleep(0.05)

    async def _listen(self, base_url: str, history: list[dict[str, Any]] | None) -> None:
        if self._stop.done():
            return
        token: str | None = None
        request_id: str | None = None
        body = {"query": self.query, "history": history or [], "stream": True}
        path = "/api/ask"
        headers = {}
        if self._guide:
            path = f"/api/sop/{self._guide['session_id']}/generate"
            headers["X-Guide-Token"] = self._guide["session_token"]
            body = {"generation_id": self._guide["generation_id"]}
        read_timeout = max(8, config.sse_heartbeat_interval() * 2)
        async with httpx.AsyncClient(base_url=base_url, timeout=httpx.Timeout(read_timeout, connect=5),
                                     trust_env=config.use_system_proxy(base_url)) as client:

            async def read() -> None:
                nonlocal token, request_id
                async with client.stream("POST", path, headers=headers, json=body) as response:
                    response.raise_for_status()
                    event = ""
                    async for line in response.aiter_lines():
                        if line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            data = json.loads(line[5:])
                            if not isinstance(data, dict):
                                continue
                            if event == "meta":
                                token, request_id = data.get("cancel_token"), data.get("request_id")
                                self.msg_id = data.get("msg_id") or ""
                            elif event != "heartbeat":
                                await self._put(event, data)
                            if event in ("final", "error", "cancelled"):
                                return

            read_task = asyncio.create_task(read())
            stop_task = asyncio.wrap_future(self._stop)
            try:
                budget = config.ask_total_timeout() if self._guide else config.qa_total_timeout()
                async with asyncio.timeout(budget + 5):
                    completed, _ = await asyncio.wait((read_task, stop_task), return_when=asyncio.FIRST_COMPLETED)
                    if stop_task in completed and not read_task.done() and token and request_id:
                        # 显式取消失败时，关闭 SSE 连接仍会触发后端断开处理。
                        with suppress(httpx.HTTPError):
                            await client.post(f"/api/ask/{request_id}/cancel", json={"token": token}, timeout=1)
                    if read_task in completed:
                        await read_task
            except (httpx.HTTPError, TimeoutError, ValueError):
                self._network_error = "问答连接中断，请重试或使用资料检索。"
            finally:
                read_task.cancel()
                await asyncio.gather(read_task, return_exceptions=True)

    def poll(self) -> bool:
        """收取当前任务的事件。返回值表示网络任务和事件消费均已结束。"""
        done = self._done.is_set()
        while True:
            try:
                event, data = self._events.get_nowait()
            except Empty:
                if done and self.error is None:
                    self.error = self._network_error
                return done
            if event == "progress":
                self.stage = data.get("message") or self.stage
            elif event == "retry":
                attempt = data.get("attempt")
                self.stage = f"模型连接中断，准备第 {attempt} 次尝试" if attempt else "模型连接中断，正在重试"
            elif event == "delta" and data.get("seq", 0) > self._sequence:
                self._sequence = data["seq"]
                text = data.get("text") or ""
                self.answer += text
                if data.get("verified") is False:
                    self.unverified.append({"text": text, "note": data.get("note") or ""})
                for entry in data.get("citations") or []:
                    self.citations[entry["idx"]] = entry
            elif event == "clarification":
                self.clarification = {"question": data.get("question", ""), "options": data.get("options") or []}
            elif event == "final":
                self.final = data
            elif event in ("error", "cancelled"):
                self.error = data.get("detail", "已停止回答。")

    def partial(self, reason: str) -> dict[str, Any]:
        """中断时用已收到内容构造与 AskResponse 同形的结果。"""
        return {
            "msg_id": self.msg_id, "answer": self.answer or reason,
            "citations": [self.citations[index] for index in sorted(self.citations)],
            "result_status": "interrupted",
            "confidence": {"level": "low", "reason": reason},
            "clarification": self.clarification, "followups": [], "guide": None,
            "problems": [{"sentence": item["text"], "reason": item["note"]} for item in self.unverified],
            "latency_ms": self.elapsed_ms(),
        }
