import asyncio
import json
from urllib.request import Request, urlopen

import pytest
from app.llm.router_bridge import RouterLLMBridge


class FakeChunk:
    def __init__(self, delta=None, finish_reason=None, usage=None):
        self.choices = [{"delta": delta or {}, "finish_reason": finish_reason}]
        self.usage = usage


class FakeRouter:
    def __init__(self):
        self.seen_messages = []
        self.seen_kwargs = {}

    async def ainvoke(self, messages, **kwargs):
        self.seen_messages = messages
        self.seen_kwargs = kwargs
        return {
            "choices": [{
                "message": {"role": "assistant", "content": "Olá", "tool_calls": [{
                    "id": "call-1", "type": "function", "function": {"name": "buscar", "arguments": "{}"},
                }]},
                "finish_reason": "tool_calls",
            }],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        }

    async def astream_raw(self, messages, **kwargs):
        self.seen_messages = messages
        self.seen_kwargs = kwargs
        yield FakeChunk({"reasoning_content": "Pensando"})
        yield FakeChunk({"content": "Olá", "tool_calls": [{"index": 0, "id": "call-1", "type": "function", "function": {"name": "buscar", "arguments": "{\"q\":"}}]})
        yield FakeChunk({"tool_calls": [{"index": 0, "function": {"arguments": "\"água\"}"}}]})
        yield FakeChunk({}, finish_reason="tool_calls", usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5})


def _request(url, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=body, method="POST" if payload is not None else "GET")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    with urlopen(req, timeout=3) as response:
        return response.status, response.headers, response.read().decode()


def test_models_and_non_stream_completion_use_openai_contract():
    router = FakeRouter()
    with RouterLLMBridge(router=router, model="router-maestro") as bridge:
        status, _, body = _request(f"{bridge.base_url}/models")
        assert status == 200
        assert json.loads(body)["data"][0]["id"] == "router-maestro"

        status, _, body = _request(f"{bridge.base_url}/chat/completions", {
            "model": "router-maestro", "messages": [{"role": "user", "content": "Oi"}],
        })
        payload = json.loads(body)
        assert status == 200
        assert payload["choices"][0]["finish_reason"] == "tool_calls"
        assert payload["choices"][0]["message"]["tool_calls"][0]["id"] == "call-1"
        assert payload["usage"]["total_tokens"] == 5
        assert router.seen_messages[0].content == "Oi"


def test_non_stream_reasoning_trace_does_not_duplicate_structured_visible_text():
    class ReasoningRouter(FakeRouter):
        async def ainvoke(self, messages, **kwargs):
            self.seen_messages = messages
            self.seen_kwargs = kwargs
            return {
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": "SIM",
                        "reasoning_content": "Plano. ",
                        "reasoning_details": [
                            {"type": "reasoning.text", "text": "Chequei a ferramenta."},
                            {"type": "reasoning.encrypted", "data": "opaque-private"},
                        ],
                    },
                    "finish_reason": "stop",
                }],
            }

    router = ReasoningRouter()
    with RouterLLMBridge(router=router) as bridge:
        status, _, _ = _request(f"{bridge.base_url}/chat/completions", {
            "messages": [{"role": "user", "content": "Oi"}],
        })
        trace = bridge.reasoning_trace()

    assert status == 200
    assert len(trace) == 1
    assert isinstance(trace[0]["call_key"], str) and trace[0]["call_key"]
    assert trace[0]["reasoning"] == ["Plano. Chequei a ferramenta."]
    assert trace[0]["tool_call_ids"] == []


def test_tool_schema_types_are_normalized_for_openai_providers():
    class OptionsRouter(FakeRouter):
        def __init__(self):
            super().__init__()
            self.seen_options = None

        async def ainvoke(self, messages, **options):
            self.seen_messages = messages
            self.seen_options = options
            return {
                "choices": [{
                    "message": {"role": "assistant", "content": "OK"},
                    "finish_reason": "stop",
                }],
            }

    router = OptionsRouter()
    tools = [{
        "type": "function",
        "function": {
            "name": "salvar_aprendizado",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "categoria": {"type": "STRING"},
                    "quantidade": {"type": "INTEGER"},
                    "tags": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
            },
        },
    }]

    with RouterLLMBridge(router=router) as bridge:
        status, _, _ = _request(f"{bridge.base_url}/chat/completions", {
            "messages": [{"role": "user", "content": "Oi"}],
            "tools": tools,
        })

    assert status == 200
    assert router.seen_options["tools"][0]["type"] == "function"
    schema = router.seen_options["tools"][0]["function"]["parameters"]
    assert schema["type"] == "object"
    assert schema["properties"]["categoria"]["type"] == "string"
    assert schema["properties"]["quantidade"]["type"] == "integer"
    assert schema["properties"]["tags"]["type"] == "array"
    assert schema["properties"]["tags"]["items"]["type"] == "string"


def test_stream_preserves_reasoning_tool_fragments_finish_reason_and_usage():
    with RouterLLMBridge(router=FakeRouter()) as bridge:
        status, headers, body = _request(f"{bridge.base_url}/chat/completions", {
            "messages": [{"role": "user", "content": "Oi"}],
            "stream": True,
            "stream_options": {"include_usage": True},
        })
        assert status == 200
        assert headers["Content-Type"].startswith("text/event-stream")
        frames = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: {")]
        assert frames[0]["choices"][0]["delta"]["reasoning_content"] == "Pensando"
        assert frames[1]["choices"][0]["delta"]["tool_calls"][0]["id"] == "call-1"
        assert frames[2]["choices"][0]["delta"]["tool_calls"][0]["function"]["arguments"] == "\"água\"}"
        assert frames[3]["choices"][0]["finish_reason"] == "tool_calls"
        assert frames[-1]["usage"]["total_tokens"] == 5
    assert body.rstrip().endswith("data: [DONE]")


def test_stream_forwards_reasoning_request_and_preserves_structured_reasoning_details():
    class ReasoningRouter(FakeRouter):
        async def astream_raw(self, messages, **kwargs):
            self.seen_messages = messages
            self.seen_kwargs = kwargs
            yield FakeChunk({
                "reasoning_details": [
                    {"type": "reasoning.text", "text": "Comparando opções."},
                    {"type": "reasoning.encrypted", "data": "opaque", "id": "private-1"},
                ]
            })

    router = ReasoningRouter()
    with RouterLLMBridge(router=router) as bridge:
        status, _, body = _request(f"{bridge.base_url}/chat/completions", {
            "messages": [{"role": "user", "content": "Oi"}],
            "stream": True,
            "reasoning": {"effort": "medium"},
        })

    frames = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: {")]
    delta = frames[0]["choices"][0]["delta"]
    assert status == 200
    assert router.seen_kwargs["reasoning"] == {"effort": "medium"}
    assert delta["reasoning_content"] == "Comparando opções."
    assert delta["reasoning_details"][1]["data"] == "opaque"


@pytest.mark.asyncio
async def test_stream_reasoning_listener_receives_delta_before_stream_finishes():
    class SlowReasoningRouter(FakeRouter):
        async def astream_raw(self, messages, **kwargs):
            self.seen_messages = messages
            self.seen_kwargs = kwargs
            yield FakeChunk({"reasoning_content": "Primeiro delta. "})
            await asyncio.sleep(0.25)
            yield FakeChunk({"content": "Resposta"}, finish_reason="stop")

    router = SlowReasoningRouter()
    received = asyncio.Queue()
    with RouterLLMBridge(router=router) as bridge:
        bridge.set_reasoning_listener(
            lambda call_key, text: received.put_nowait((call_key, text)),
            loop=asyncio.get_running_loop(),
        )
        request_task = asyncio.create_task(asyncio.to_thread(
            _request,
            f"{bridge.base_url}/chat/completions",
            {
                "messages": [{"role": "user", "content": "Oi"}],
                "stream": True,
            },
        ))

        call_key, text = await asyncio.wait_for(received.get(), timeout=1)
        assert isinstance(call_key, str) and call_key
        assert text == "Primeiro delta. "
        assert not request_task.done()

        status, _, _ = await request_task
        assert status == 200


@pytest.mark.asyncio
async def test_clear_reasoning_listener_invalidates_an_already_scheduled_delta():
    received = []
    bridge = RouterLLMBridge(router=FakeRouter())
    bridge.set_reasoning_listener(
        lambda call_key, text: received.append((call_key, text)),
        loop=asyncio.get_running_loop(),
    )

    bridge._publish_reasoning_delta("call-stale", "late reasoning")
    bridge.clear_reasoning_listener()
    await asyncio.sleep(0)

    assert received == []


def test_provider_error_is_openai_error_envelope():
    class ErrorRouter(FakeRouter):
        async def ainvoke(self, messages):
            raise RuntimeError("provider unavailable")

    with RouterLLMBridge(router=ErrorRouter()) as bridge:
        request = Request(f"{bridge.base_url}/chat/completions", method="POST", data=json.dumps({"messages": [{"role": "user", "content": "Oi"}]}).encode(), headers={"Content-Type": "application/json"})
        with pytest.raises(Exception) as exc_info:
            urlopen(request, timeout=3)
        assert "provider unavailable" in exc_info.value.read().decode()


def test_stream_provider_error_is_an_sse_error_event():
    class ErrorRouter(FakeRouter):
        async def astream_raw(self, messages):
            raise RuntimeError("stream unavailable")
            yield  # keep this function an async generator

    with RouterLLMBridge(router=ErrorRouter()) as bridge:
        status, headers, body = _request(f"{bridge.base_url}/chat/completions", {
            "messages": [{"role": "user", "content": "Oi"}], "stream": True,
        })
        assert status == 200
        assert headers["Content-Type"].startswith("text/event-stream")
        assert '"type": "server_error"' in body
        assert body.rstrip().endswith("data: [DONE]")


def test_stream_client_disconnect_is_terminal_and_does_not_write_an_error_to_dead_socket():
    class DisconnectingWriter:
        def __init__(self):
            self.attempts = 0

        def write(self, _body):
            self.attempts += 1
            if self.attempts >= 2:
                raise BrokenPipeError("client disconnected")

        def flush(self):
            return None

    class DisconnectingHandler:
        def __init__(self):
            self.wfile = DisconnectingWriter()

        def send_response(self, _status):
            return None

        def send_header(self, _name, _value):
            return None

        def end_headers(self):
            return None

    class StreamingRouter(FakeRouter):
        async def astream_raw(self, messages, **kwargs):
            yield FakeChunk({"content": "primeiro"})
            yield FakeChunk({"content": "segundo"}, finish_reason="stop")

    handler = DisconnectingHandler()
    bridge = RouterLLMBridge(router=StreamingRouter())

    bridge.write_stream(handler, [], {"stream": True})

    assert handler.wfile.attempts == 2


@pytest.mark.asyncio
async def test_agy_compaction_reasoning_is_not_published_to_turn_listener():
    class CheckpointRouter(FakeRouter):
        async def astream_raw(self, messages, **kwargs):
            self.seen_messages = messages
            yield FakeChunk({"reasoning_content": "checkpoint-internal"})
            yield FakeChunk({"content": "continuation summary"}, finish_reason="stop")

    received = []
    router = CheckpointRouter()
    with RouterLLMBridge(router=router) as bridge:
        bridge.set_reasoning_listener(
            lambda call_key, value: received.append((call_key, value)),
            loop=asyncio.get_running_loop(),
        )
        status, _, body = await asyncio.to_thread(
            _request,
            f"{bridge.base_url}/chat/completions",
            {
                "messages": [{
                    "role": "user",
                    "content": "You have been working for a while. Write a continuation summary so the work can continue after context compaction.",
                }],
                "stream": True,
            },
        )
        await asyncio.sleep(0)

    assert status == 200
    assert "checkpoint-internal" in body
    assert received == []
