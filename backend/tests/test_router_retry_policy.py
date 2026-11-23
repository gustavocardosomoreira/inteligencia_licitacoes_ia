import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from langchain_core.messages import HumanMessage
from litellm.exceptions import RateLimitError, ServiceUnavailableError, Timeout

from app.llm.router import RouterLLM
from app.llm.circuit_breaker import CircuitBreaker


@pytest.fixture(autouse=True)
def _use_explicit_router_config(monkeypatch):
    """Keep retry-policy tests independent from provider rows created by other tests."""
    monkeypatch.setattr(RouterLLM, "_get_active_configs", lambda self: self.models_config)
    monkeypatch.setattr(
        "app.llm.router.check_model_rate_limit", lambda _model: (False, None, None)
    )


class _AlwaysUnavailableHandler(BaseHTTPRequestHandler):
    request_count = 0

    def do_POST(self):
        type(self).request_count += 1
        body = b'{"error":{"message":"temporarily unavailable","type":"server_error"}}'
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class _RecoverOnThirdRequestHandler(BaseHTTPRequestHandler):
    request_count = 0

    def do_POST(self):
        type(self).request_count += 1
        if type(self).request_count <= 2:
            status = 503
            body = b'{"error":{"message":"temporarily unavailable","type":"server_error"}}'
        else:
            status = 200
            body = (
                b'{"id":"chatcmpl-test","object":"chat.completion","created":0,'
                b'"model":"router-lock-probe","choices":[{"index":0,"message":'
                b'{"role":"assistant","content":"unexpected recovery"},"finish_reason":"stop"}],'
                b'"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}'
            )
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class _SlowSuccessHandler(BaseHTTPRequestHandler):
    request_count = 0

    def do_POST(self):
        type(self).request_count += 1
        time.sleep(1.5)
        body = (
            b'{"id":"chatcmpl-slow","object":"chat.completion","created":0,'
            b'"model":"router-timeout-probe","choices":[{"index":0,"message":'
            b'{"role":"assistant","content":"too late"},"finish_reason":"stop"}],'
            b'"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}'
        )
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def log_message(self, format, *args):
        return


@pytest.fixture
def unavailable_openai_endpoint():
    _AlwaysUnavailableHandler.request_count = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _AlwaysUnavailableHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", _AlwaysUnavailableHandler
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture
def recover_on_third_openai_endpoint():
    _RecoverOnThirdRequestHandler.request_count = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _RecoverOnThirdRequestHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", _RecoverOnThirdRequestHandler
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture
def slow_openai_endpoint():
    _SlowSuccessHandler.request_count = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SlowSuccessHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", _SlowSuccessHandler
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_invoke_one_router_attempt_makes_one_provider_request(unavailable_openai_endpoint):
    api_base, handler = unavailable_openai_endpoint
    router = RouterLLM(
        models_config=[
            {
                "model": "openai/router-retry-probe",
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 0,
                "base_backoff_seconds": 0,
                "timeout": 2,
            }
        ]
    )

    with pytest.raises(ServiceUnavailableError):
        router.invoke("retry probe")

    assert handler.request_count == 1


def test_sync_invoke_enforces_the_configured_provider_timeout(slow_openai_endpoint):
    api_base, _handler = slow_openai_endpoint
    router = RouterLLM(
        models_config=[{
            "model": "openai/router-timeout-probe",
            "api_base": api_base,
            "api_key": "test-key",
            "max_retries": 0,
            "timeout": 0.1,
        }]
    )

    started_at = time.monotonic()
    with pytest.raises(Timeout):
        router.invoke("timeout probe")
    elapsed = time.monotonic() - started_at

    assert elapsed < 0.8


def test_local_extraction_deadlines_do_not_disable_maestro_provider(monkeypatch):
    """Three locally expired operations must leave the shared model usable."""
    import litellm

    model = "openai/shared-maestro-provider"
    circuit = CircuitBreaker()
    circuit._memory_state[model] = {
        "state": "closed", "failure_count": 0,
        "last_failure_at": None, "opened_at": None,
    }
    monkeypatch.setattr(circuit, "_sync_to_db", lambda *args: None)
    monkeypatch.setattr("app.llm.router.circuit_breaker", circuit)
    monkeypatch.setattr("app.llm.router.check_model_rate_limit", lambda _: (False, None, None))
    monkeypatch.setattr(RouterLLM, "_create_log_entry", lambda *args: None)
    monkeypatch.setattr(RouterLLM, "_update_log_entry", lambda *args, **kwargs: None)

    def completion(**kwargs):
        if kwargs["messages"][-1]["content"] == "extract prices":
            time.sleep(0.2)
        return litellm.ModelResponse(
            model=model,
            choices=[{"message": {"role": "assistant", "content": "Maestro can continue"}}],
        )

    monkeypatch.setattr(litellm, "completion", completion)
    router = RouterLLM(models_config=[{
        "model": model, "api_key": "test-key", "max_retries": 0, "timeout": 0.02,
    }])
    for _ in range(3):
        with pytest.raises(Timeout):
            router.invoke("extract prices")

    assert circuit.should_allow_request(model) == (True, "closed", None)
    assert router.invoke("continue research", timeout=1).content == "Maestro can continue"


@pytest.mark.parametrize("error_type", [Timeout, ServiceUnavailableError, RateLimitError])
def test_provider_failures_still_open_shared_circuit(monkeypatch, error_type):
    """A provider-reported failure retains its shared protection policy."""
    import litellm

    model = "openai/unavailable-shared-provider"
    circuit = CircuitBreaker()
    circuit._memory_state[model] = {
        "state": "closed", "failure_count": 0,
        "last_failure_at": None, "opened_at": None,
    }
    monkeypatch.setattr(circuit, "_sync_to_db", lambda *args: None)
    monkeypatch.setattr("app.llm.router.circuit_breaker", circuit)
    monkeypatch.setattr("app.llm.router.check_model_rate_limit", lambda _: (False, None, None))
    monkeypatch.setattr(RouterLLM, "_create_log_entry", lambda *args: None)
    monkeypatch.setattr(RouterLLM, "_update_log_entry", lambda *args, **kwargs: None)

    def completion(**kwargs):
        raise error_type("provider unavailable", model=model, llm_provider="openai")

    monkeypatch.setattr(litellm, "completion", completion)
    router = RouterLLM(models_config=[{
        "model": model, "api_key": "test-key", "max_retries": 0, "timeout": 1,
    }])
    for _ in range(3):
        with pytest.raises(error_type):
            router.invoke("provider probe")

    assert circuit.get_state(model)["state"] == "open"


def test_forced_model_respects_configured_retry_bound(recover_on_third_openai_endpoint, monkeypatch):
    api_base, handler = recover_on_third_openai_endpoint
    model = "openai/router-lock-probe"
    router = RouterLLM(
        models_config=[
            {
                "model": model,
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 1,
                "base_backoff_seconds": 0,
                "timeout": 2,
            }
        ],
        forced_model=model,
    )
    monkeypatch.setattr("app.llm.router.time.sleep", lambda _: None)

    with pytest.raises(ServiceUnavailableError):
        router.invoke("locked retry probe")

    assert handler.request_count == 2


def test_sync_invoke_allows_call_site_to_bound_nested_retry_budget(
    unavailable_openai_endpoint,
    monkeypatch,
):
    """Nested inference must be able to override the provider-wide retry budget."""
    api_base, handler = unavailable_openai_endpoint
    router = RouterLLM(
        models_config=[
            {
                "model": "openai/router-nested-retry-probe",
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 3,
                "base_backoff_seconds": 0,
                "timeout": 2,
            }
        ]
    )
    monkeypatch.setattr("app.llm.router.time.sleep", lambda _: None)

    with pytest.raises(Exception):
        router.invoke("nested extraction probe", max_retries=0)

    assert handler.request_count == 1


def test_no_fallback_respects_configured_retry_bound(recover_on_third_openai_endpoint, monkeypatch):
    api_base, handler = recover_on_third_openai_endpoint
    model = "openai/router-lock-probe"
    router = RouterLLM(
        models_config=[
            {
                "model": model,
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 1,
                "base_backoff_seconds": 0,
                "timeout": 2,
            },
            {
                "model": "openai/should-not-fallback",
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 0,
                "timeout": 2,
            },
        ],
        no_fallback=True,
    )
    monkeypatch.setattr("app.llm.router.time.sleep", lambda _: None)

    with pytest.raises(ServiceUnavailableError):
        router.invoke("no fallback retry probe")

    assert handler.request_count == 2


@pytest.mark.asyncio
async def test_ainvoke_one_router_attempt_makes_one_provider_request(unavailable_openai_endpoint):
    api_base, handler = unavailable_openai_endpoint
    router = RouterLLM(
        models_config=[
            {
                "model": "openai/router-async-retry-probe",
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 0,
                "base_backoff_seconds": 0,
                "timeout": 2,
            }
        ]
    )

    with pytest.raises(ServiceUnavailableError):
        await router.ainvoke("async retry probe")

    assert handler.request_count == 1


@pytest.mark.asyncio
async def test_astream_raw_one_router_attempt_makes_one_provider_request(unavailable_openai_endpoint):
    api_base, handler = unavailable_openai_endpoint
    router = RouterLLM(
        models_config=[
            {
                "model": "openai/router-raw-stream-retry-probe",
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 0,
                "base_backoff_seconds": 0,
                "timeout": 2,
            }
        ]
    )

    with pytest.raises(ServiceUnavailableError):
        async for _ in router.astream_raw([HumanMessage(content="raw stream retry probe")]):
            pass

    assert handler.request_count == 1


@pytest.mark.asyncio
async def test_astream_raw_enforces_timeout_while_provider_stream_is_stalled(monkeypatch):
    provider_started_at = None

    async def stalled_stream():
        await asyncio.sleep(0.3)
        if False:
            yield None

    async def fake_acompletion(**_kwargs):
        nonlocal provider_started_at
        provider_started_at = time.monotonic()
        return stalled_stream()

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    router = RouterLLM(
        models_config=[{
            "model": "openai/router-stream-timeout-probe",
            "api_key": "test-key",
            "max_retries": 0,
            "timeout": 0.03,
        }],
        no_fallback=True,
    )

    with pytest.raises(TimeoutError):
        async for _ in router.astream_raw([HumanMessage(content="stalled stream timeout probe")]):
            pass
    elapsed = time.monotonic() - provider_started_at

    assert elapsed < 0.15


@pytest.mark.asyncio
async def test_astream_raw_allows_progressing_response_longer_than_timeout(monkeypatch):
    async def progressing_stream():
        for _ in range(6):
            await asyncio.sleep(0.02)
            yield {"choices": [{"delta": {"reasoning_content": "progress"}}]}
        yield {"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}

    async def fake_acompletion(**_kwargs):
        return progressing_stream()

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    router = RouterLLM(models_config=[{
        "model": "openai/progress-timeout-probe", "api_key": "test-key",
        "timeout": 0.07, "max_retries": 0,
    }], no_fallback=True)
    chunks = [chunk async for chunk in router.astream_raw([HumanMessage(content="probe")])]
    assert chunks[-1]["choices"][0]["delta"]["content"] == "OK"


@pytest.mark.asyncio
async def test_astream_raw_times_out_stall_after_output_without_retry(monkeypatch):
    calls = []

    async def stalled_stream():
        yield {"choices": [{"delta": {"content": "partial"}}]}
        await asyncio.sleep(0.2)

    async def fake_acompletion(**_kwargs):
        calls.append(1)
        return stalled_stream()

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    router = RouterLLM(models_config=[{
        "model": "openai/partial-timeout-probe", "api_key": "test-key",
        "timeout": 0.03, "max_retries": 3,
    }], no_fallback=True)
    with pytest.raises(TimeoutError):
        async for _ in router.astream_raw([HumanMessage(content="probe")]):
            pass
    assert calls == [1]


@pytest.mark.asyncio
async def test_astream_raw_empty_keepalives_do_not_extend_timeout(monkeypatch):
    async def empty_stream():
        for _ in range(20):
            await asyncio.sleep(0.01)
            yield {"choices": [{"delta": {}}]}

    async def fake_acompletion(**_kwargs):
        return empty_stream()

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    router = RouterLLM(models_config=[{
        "model": "openai/empty-timeout-probe", "api_key": "test-key",
        "timeout": 0.04, "max_retries": 0,
    }], no_fallback=True)
    with pytest.raises(TimeoutError):
        async for _ in router.astream_raw([HumanMessage(content="probe")]):
            pass


@pytest.mark.asyncio
async def test_astream_raw_retries_hard_timeout_before_any_output(monkeypatch):
    attempts = 0

    async def stalled_stream():
        await asyncio.sleep(0.08)
        if False:
            yield None

    async def successful_stream():
        yield {
            "choices": [{
                "delta": {"content": "OK"},
                "finish_reason": "stop",
            }]
        }

    async def fake_acompletion(**_kwargs):
        nonlocal attempts
        attempts += 1
        return stalled_stream() if attempts == 1 else successful_stream()

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    monkeypatch.setattr("app.llm.router.random.uniform", lambda *_args: 0.0)
    router = RouterLLM(
        models_config=[{
            "model": "openai/router-stream-timeout-retry-probe",
            "api_key": "test-key",
            "max_retries": 1,
            "base_backoff_seconds": 0,
            "timeout": 0.03,
        }],
        no_fallback=True,
    )

    chunks = []
    async for chunk in router.astream_raw([HumanMessage(content="retry timeout probe")]):
        chunks.append(chunk)

    assert attempts == 2
    assert chunks[0]["choices"][0]["delta"]["content"] == "OK"


@pytest.mark.asyncio
async def test_astream_raw_honors_rate_limit_cooldown_before_provider_call(monkeypatch):
    sleeps = []
    provider_calls = 0
    rate_limit_checks = iter([
        (True, "HTTP 429 Rate Limit recebido do provedor", 7.0),
        (False, None, None),
    ])

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    async def fake_stream():
        yield {"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}

    async def fake_acompletion(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return fake_stream()

    monkeypatch.setattr("app.llm.router.check_model_rate_limit", lambda _model: next(rate_limit_checks))
    monkeypatch.setattr("app.llm.router.asyncio.sleep", fake_sleep)
    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    monkeypatch.setattr("app.llm.router.circuit_breaker.should_allow_request", lambda _model: (True, "closed", None))
    monkeypatch.setattr("app.llm.router.circuit_breaker.record_success", lambda _model: None)

    router = RouterLLM(models_config=[{
        "model": "openai/router-stream-rate-limit-probe",
        "api_key": "test-key",
        "max_retries": 0,
        "timeout": 2,
    }])
    router._create_log_entry = lambda *_args, **_kwargs: None

    chunks = [chunk async for chunk in router.astream_raw([HumanMessage(content="rate limit probe")])]

    assert sleeps == [7.0]
    assert provider_calls == 1
    assert len(chunks) == 1


@pytest.mark.asyncio
async def test_astream_raw_honors_open_circuit_cooldown_when_only_provider(monkeypatch):
    sleeps = []
    provider_calls = 0
    circuit_checks = iter([
        (False, "open", 6.0),
        (True, "half_open", None),
    ])

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    async def fake_stream():
        yield {"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}

    async def fake_acompletion(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return fake_stream()

    monkeypatch.setattr("app.llm.router.circuit_breaker.should_allow_request", lambda _model: next(circuit_checks))
    monkeypatch.setattr("app.llm.router.circuit_breaker.record_success", lambda _model: None)
    monkeypatch.setattr("app.llm.router.check_model_rate_limit", lambda _model: (False, None, None))
    monkeypatch.setattr("app.llm.router.asyncio.sleep", fake_sleep)
    monkeypatch.setattr("litellm.acompletion", fake_acompletion)

    router = RouterLLM(models_config=[{
        "model": "openai/router-stream-circuit-probe",
        "api_key": "test-key",
        "max_retries": 0,
        "timeout": 2,
    }])
    router._create_log_entry = lambda *_args, **_kwargs: None

    chunks = [chunk async for chunk in router.astream_raw([HumanMessage(content="circuit probe")])]

    assert sleeps == [6.0]
    assert provider_calls == 1
    assert len(chunks) == 1


@pytest.mark.asyncio
async def test_astream_events_one_router_attempt_makes_one_provider_request(unavailable_openai_endpoint):
    api_base, handler = unavailable_openai_endpoint
    router = RouterLLM(
        models_config=[
            {
                "model": "openai/router-event-stream-retry-probe",
                "api_base": api_base,
                "api_key": "test-key",
                "max_retries": 0,
                "base_backoff_seconds": 0,
                "timeout": 2,
            }
        ]
    )

    with pytest.raises(ServiceUnavailableError):
        async for _ in router.astream_events([HumanMessage(content="event stream retry probe")]):
            pass

    assert handler.request_count == 1
