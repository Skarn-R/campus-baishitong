"""模型 HTTP 客户端连接复用测试。"""
import asyncio
import json
import time
from contextlib import aclosing

import httpx
import pytest

from agent.llm import DeepSeekClient
from agent.llm_guard import CallMetrics


def test_timeout_view_reuses_http_connection_pool():
    requests = []

    def respond(request):
        requests.append(request)
        body = json.dumps({"choices": [{"message": {"content": "答复"}}]}).encode()
        return httpx.Response(200, content=body)

    pool = httpx.Client(transport=httpx.MockTransport(respond))
    model = DeepSeekClient("test-key", "https://model.example/v1", "test-model", client=pool)
    try:
        assert model.with_timeout(3).chat([], 0) == "答复"
        assert model.with_timeout(2).chat([], 0) == "答复"
        assert len(requests) == 2
        assert all(request.url.path == "/v1/chat/completions" for request in requests)
    finally:
        model.close()


def test_reasoning_fragments_do_not_extend_first_content_timeout(monkeypatch):
    monkeypatch.setenv("LLM_FIRST_CONTENT_TIMEOUT", "0.1")

    class ReasoningStream(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            while True:
                yield b'data: {"choices":[{"delta":{"reasoning_content":"wait"}}]}\n\n'
                await asyncio.sleep(0.02)

        async def aclose(self):
            self.closed = True

    async def check():
        stream = ReasoningStream()
        upstream = httpx.MockTransport(lambda _: httpx.Response(200, stream=stream))
        metrics = CallMetrics()
        model = DeepSeekClient("test-key", "https://model.example/v1", "test-model")
        try:
            async with httpx.AsyncClient(transport=upstream) as pool:
                async with aclosing(model.request_async(
                    pool, [], 0, stream=True, deadline=time.monotonic() + 1,
                    metrics=metrics, on_retry=None,
                )) as parts:
                    with pytest.raises(RuntimeError, match="TimeoutError"):
                        await anext(parts)
            assert stream.closed and metrics.attempts == 1
        finally:
            model.close()

    asyncio.run(check())


def test_async_retry_only_before_first_content(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_BACKOFF", "0.01")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    monkeypatch.setenv("LLM_MAX_CONCURRENCY", "1")

    class BrokenStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"delta":{"content":"start"}}]}\n\n'
            raise httpx.ReadError("connection closed")

    async def check():
        metrics = CallMetrics()
        notices = []

        async def notice(index, delay):
            notices.append((index, delay))

        def upstream(request):
            if metrics.attempts == 1:
                return httpx.Response(503)
            if metrics.attempts == 2:
                return httpx.Response(200, stream=BrokenStream())
            return httpx.Response(200, content=b'data: [DONE]\n\n')

        model = DeepSeekClient("test-key", "https://model.example/v1", "test-model")
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as pool:
                async with aclosing(model.request_async(
                    pool, [], 0, stream=True, deadline=time.monotonic() + 2,
                    metrics=metrics, on_retry=notice,
                )) as parts:
                    assert await anext(parts) == "start"
                    with pytest.raises(RuntimeError, match="ReadError"):
                        await anext(parts)
                assert metrics.attempts == 2 and notices == [(2, 0.01)]
                output = [part async for part in model.request_async(
                    pool, [], 0, stream=True, deadline=time.monotonic() + 2,
                    metrics=metrics, on_retry=None,
                )]
                assert output == [] and metrics.attempts == 3
        finally:
            model.close()

    asyncio.run(check())
