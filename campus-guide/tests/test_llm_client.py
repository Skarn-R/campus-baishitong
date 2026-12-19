"""模型 HTTP 客户端连接复用测试。"""
import asyncio
import json
import time
from contextlib import aclosing

import httpx
import pytest

from agent.llm import DeepSeekClient, ToolCall, ToolsUnsupported
from agent.llm_guard import CallMetrics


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
        async with httpx.AsyncClient(transport=upstream) as pool:
            async with aclosing(model.request_async(
                pool, [], 0, stream=True, deadline=time.monotonic() + 1,
                metrics=metrics, on_retry=None,
            )) as parts:
                with pytest.raises(RuntimeError, match="TimeoutError"):
                    await anext(parts)
        assert stream.closed and metrics.attempts == 1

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

    asyncio.run(check())


def _sse(*chunks):
    lines = [f"data: {json.dumps({'choices': [chunk]}, ensure_ascii=False)}\n\n" for chunk in chunks]
    return "".join(lines).encode()


async def _collect(upstream, tools=None, *, metrics=None, on_retry=None, stop_after=None):
    model = DeepSeekClient("test-key", "https://model.example/v1", "test-model")
    metrics = metrics or CallMetrics()
    events = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as pool:
        async for event in model.chat_tools_async(
            pool, [{"role": "user", "content": "问"}], tools, "auto" if tools else None,
            temperature=0, deadline=time.monotonic() + 3, metrics=metrics, on_retry=on_retry,
        ):
            events.append(event)
    return events, metrics


TOOLS = [{"type": "function", "function": {"name": "search_policy", "parameters": {"type": "object"}}}]


def test_chat_tools_text_stream_has_no_tool_calls():
    body = _sse(
        {"delta": {"reasoning_content": "想"}},
        {"delta": {"content": "你好"}},
        {"delta": {"content": "，同学"}},
        {"delta": {"content": ""}, "finish_reason": "stop"},
    ) + b"data: [DONE]\n\n"
    events, metrics = asyncio.run(_collect(lambda _: httpx.Response(200, content=body), TOOLS))
    assert events == [("text", "你好"), ("text", "，同学")]
    assert metrics.attempts == 1


def test_chat_tools_merges_parallel_tool_call_fragments():
    def call(index, **fields):
        return {"delta": {"tool_calls": [{"index": index, **fields}]}}

    body = _sse(
        {"delta": {"content": "我来查"}},
        call(0, id="c0", type="function", function={"name": "search_", "arguments": ""}),
        call(0, function={"arguments": '{"query":'}),
        call(1, id="c1", type="function", function={"name": "read_document", "arguments": '{"ref"'}),
        call(0, function={"name": "policy", "arguments": '"奖学金"}'}),
        call(1, function={"arguments": ": 2}"}),
        {"delta": {"content": ""}, "finish_reason": "tool_calls"},
    ) + b"data: [DONE]\n\n"
    seen = []

    def upstream(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=body)

    events, _ = asyncio.run(_collect(upstream, TOOLS))
    assert events == [
        ("text", "我来查"),
        ("tool_calls", [
            ToolCall("c0", "search_policy", '{"query":"奖学金"}'),
            ToolCall("c1", "read_document", '{"ref": 2}'),
        ]),
    ]
    assert seen[0]["stream"] is True and seen[0]["tools"] == TOOLS and seen[0]["tool_choice"] == "auto"


def test_chat_tools_unsupported_is_not_retried():
    count = []

    def upstream(request):
        count.append(1)
        return httpx.Response(400, json={"error": {"message": "unknown field: tools"}})

    with pytest.raises(ToolsUnsupported):
        asyncio.run(_collect(upstream, TOOLS))
    assert len(count) == 1


def test_chat_tools_other_400_is_plain_runtime_error():
    def upstream(request):
        return httpx.Response(400, json={"error": {"message": "bad request"}})

    with pytest.raises(RuntimeError, match="HTTPStatusError") as info:
        asyncio.run(_collect(upstream, TOOLS))
    assert not isinstance(info.value, ToolsUnsupported)


def test_chat_tools_retries_503_before_content(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_BACKOFF", "0.01")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    body = _sse({"delta": {"content": "好"}, "finish_reason": "stop"})
    answers = [httpx.Response(503), httpx.Response(200, content=body)]
    notices = []

    async def notice(index, delay):
        notices.append(index)

    events, metrics = asyncio.run(_collect(lambda _: answers.pop(0), TOOLS, on_retry=notice))
    assert events == [("text", "好")] and metrics.attempts == 2 and notices == [2]


def test_chat_tools_no_retry_after_first_tool_fragment(monkeypatch):
    monkeypatch.setenv("LLM_RETRY_BACKOFF", "0.01")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")

    class Broken(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield _sse({"delta": {"tool_calls": [
                {"index": 0, "id": "c0", "function": {"name": "search_policy", "arguments": "{"}},
            ]}})
            raise httpx.ConnectError("断流")

    events = []

    async def run():
        model = DeepSeekClient("test-key", "https://model.example/v1", "test-model")
        metrics = CallMetrics()
        upstream = httpx.MockTransport(lambda _: httpx.Response(200, stream=Broken()))
        async with httpx.AsyncClient(transport=upstream) as pool:
            async for event in model.chat_tools_async(
                pool, [], TOOLS, "auto", temperature=0, deadline=time.monotonic() + 3,
                metrics=metrics, on_retry=None,
            ):
                events.append(event)
        return metrics

    with pytest.raises(RuntimeError, match="ConnectError"):
        asyncio.run(run())
    assert events == []


def test_chat_tools_none_omits_tool_fields():
    seen = []

    def upstream(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=_sse({"delta": {"content": "答"}, "finish_reason": "stop"}))

    events, _ = asyncio.run(_collect(upstream, None))
    assert events == [("text", "答")]
    assert "tools" not in seen[0] and "tool_choice" not in seen[0]


def test_chat_tools_missing_tool_call_id_is_filled():
    def call(index, **fields):
        return {"delta": {"tool_calls": [{"index": index, **fields}]}}

    body = _sse(
        call(0, type="function", function={"name": "search_policy", "arguments": "{}"}),
        call(1, id="", type="function", function={"name": "read_document", "arguments": "{}"}),
        {"delta": {"content": ""}, "finish_reason": "tool_calls"},
    ) + b"data: [DONE]\n\n"
    events, _ = asyncio.run(_collect(lambda _: httpx.Response(200, content=body), TOOLS))
    calls = events[-1][1]
    assert [c.id for c in calls] == ["call_0", "call_1"]


def test_chat_tools_400_mentioning_tool_but_not_unsupported_is_plain_error():
    def upstream(request):
        return httpx.Response(400, json={"error": {"message": "invalid tool_call_id in messages[3]"}})

    with pytest.raises(RuntimeError, match="HTTPStatusError") as info:
        asyncio.run(_collect(upstream, TOOLS))
    assert not isinstance(info.value, ToolsUnsupported)


@pytest.mark.parametrize("message", [
    "This model does not support function calling",
    "unrecognized request argument supplied: tools",
    "Unsupported parameter: tool_choice",
])
def test_chat_tools_explicit_unsupported_wording_degrades(message):
    def upstream(request):
        return httpx.Response(422, json={"error": {"message": message}})

    with pytest.raises(ToolsUnsupported):
        asyncio.run(_collect(upstream, TOOLS))
