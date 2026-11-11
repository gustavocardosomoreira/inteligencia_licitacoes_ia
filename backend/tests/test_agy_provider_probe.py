from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.services.agy_provider_probe import (
    AGYProviderProbeHarness,
    AGYProviderProbeService,
    EXPECTED_TERMINAL,
    ProbeInconclusive,
    PROBE_TOOL_A,
    PROBE_TOOL_B,
    ProbeLimitExceeded,
    ProbeTrace,
    ToolObservation,
    _ProbeRouterGuard,
    _inconclusive_stage_from_error,
    _probe_router_config,
    evaluate_probe_trace,
    probe_request_interval_seconds,
    sanitize_probe_error,
)


def _successful_trace() -> ProbeTrace:
    return ProbeTrace(
        llm_calls=3,
        responded_calls=3,
        tool_calls=[
            ToolObservation(PROBE_TOOL_A, 1, True),
            ToolObservation(PROBE_TOOL_B, 2, True),
        ],
        tool_results=[(PROBE_TOOL_A, 1), (PROBE_TOOL_B, 2)],
        terminal_text=EXPECTED_TERMINAL,
    )


def test_probe_evaluator_accepts_exact_two_tool_flow():
    checks, failure_stage, error = evaluate_probe_trace(_successful_trace())

    assert failure_stage is None
    assert error is None
    assert set(checks.values()) == {"passed"}


@pytest.mark.parametrize(
    ("trace", "expected_stage"),
    [
        (
            ProbeTrace(llm_calls=1, responded_calls=1, terminal_text="sem ferramenta"),
            "missing_first_tool_call",
        ),
        (
            ProbeTrace(
                llm_calls=1,
                responded_calls=1,
                tool_calls=[ToolObservation(PROBE_TOOL_A, 1, False)],
            ),
            "invalid_arguments",
        ),
        (
            ProbeTrace(
                llm_calls=1,
                responded_calls=1,
                tool_calls=[ToolObservation(PROBE_TOOL_A, 1, True)],
                tool_results=[(PROBE_TOOL_A, 1)],
            ),
            "continuation_failure",
        ),
        (
            ProbeTrace(
                llm_calls=2,
                responded_calls=2,
                tool_calls=[ToolObservation(PROBE_TOOL_A, 1, True)],
                tool_results=[(PROBE_TOOL_A, 1)],
                terminal_text="cedo demais",
            ),
            "missing_second_tool_call",
        ),
        (
            ProbeTrace(
                llm_calls=2,
                responded_calls=2,
                tool_calls=[ToolObservation(PROBE_TOOL_B, 1, True)],
            ),
            "incorrect_order",
        ),
        (
            ProbeTrace(
                llm_calls=2,
                responded_calls=2,
                tool_calls=[
                    ToolObservation(PROBE_TOOL_A, 1, True),
                    ToolObservation(PROBE_TOOL_B, 2, False),
                ],
                tool_results=[(PROBE_TOOL_A, 1)],
            ),
            "invalid_arguments",
        ),
        (
            ProbeTrace(
                llm_calls=4,
                responded_calls=4,
                tool_calls=[ToolObservation(PROBE_TOOL_A, 1, True)],
                tool_results=[(PROBE_TOOL_A, 1)],
                limit_exceeded=True,
            ),
            "non_termination",
        ),
        (
            ProbeTrace(
                llm_calls=3,
                responded_calls=3,
                tool_calls=[
                    ToolObservation(PROBE_TOOL_A, 1, True),
                    ToolObservation(PROBE_TOOL_B, 2, True),
                ],
                tool_results=[(PROBE_TOOL_A, 1), (PROBE_TOOL_B, 2)],
                terminal_text="OK 7319",
            ),
            "incorrect_terminal_response",
        ),
        (
            ProbeTrace(
                llm_calls=2,
                responded_calls=2,
                tool_calls=[
                    ToolObservation(PROBE_TOOL_A, 1, True),
                    ToolObservation(PROBE_TOOL_B, 2, True),
                ],
                tool_results=[(PROBE_TOOL_A, 1), (PROBE_TOOL_B, 2)],
                terminal_text=EXPECTED_TERMINAL,
            ),
            "continuation_failure",
        ),
    ],
)
def test_probe_evaluator_classifies_failures_separately(trace, expected_stage):
    _checks, failure_stage, _error = evaluate_probe_trace(trace)

    assert failure_stage == expected_stage


@pytest.mark.asyncio
async def test_probe_router_guard_stops_before_forwarding_call_over_limit():
    class FakeRouter:
        def __init__(self):
            self.calls = 0
            self.max_tokens = []

        async def astream_raw(self, _messages, **kwargs):
            self.calls += 1
            self.max_tokens.append(kwargs.get("max_tokens"))
            yield {"choices": []}

    router = FakeRouter()
    trace = ProbeTrace()
    guard = _ProbeRouterGuard(router, trace, max_calls=1, max_output_tokens=64)

    assert [chunk async for chunk in guard.astream_raw([], max_tokens=500)] == [
        {"choices": []}
    ]
    with pytest.raises(ProbeLimitExceeded):
        _ = [chunk async for chunk in guard.astream_raw([])]

    assert router.calls == 1
    assert router.max_tokens == [64]
    assert trace.llm_calls == 1
    assert trace.responded_calls == 1
    assert trace.limit_exceeded is True


def test_probe_error_sanitizer_redacts_credentials_and_private_payload_tail():
    message = (
        "provider failed authorization=Bearer secret-token api_key=sk-supersecret123 "
        "payload={'messages': ['private']}"
    )

    sanitized = sanitize_probe_error(message)

    assert "secret-token" not in sanitized
    assert "sk-supersecret123" not in sanitized
    assert "private" not in sanitized
    assert "[redigido]" in sanitized
    assert "payload=[omitido]" in sanitized


@pytest.mark.asyncio
async def test_probe_router_guard_paces_logical_calls_without_hidden_burst():
    class FakeRouter:
        def __init__(self):
            self.calls = 0

        async def astream_raw(self, _messages, **_kwargs):
            self.calls += 1
            yield {"choices": []}

    now = [100.0]
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    router = FakeRouter()
    trace = ProbeTrace()
    guard = _ProbeRouterGuard(
        router,
        trace,
        min_request_interval_seconds=3.0,
        sleeper=fake_sleep,
        clock=lambda: now[0],
    )

    _ = [chunk async for chunk in guard.astream_raw([])]
    _ = [chunk async for chunk in guard.astream_raw([])]

    assert router.calls == 2
    assert trace.llm_calls == 2
    assert sleeps == [3.0]


@pytest.mark.asyncio
async def test_probe_router_guard_stops_on_rate_limit_without_counting_or_forwarding_request():
    class FakeRouter:
        def __init__(self):
            self.calls = 0

        async def astream_raw(self, _messages, **_kwargs):
            self.calls += 1
            yield {"choices": []}

    availability = iter([None, ("rate_limit", "Rate limit ativo; retoma em 20s.")])
    router = FakeRouter()
    trace = ProbeTrace()
    guard = _ProbeRouterGuard(
        router,
        trace,
        availability_check=lambda: next(availability),
    )

    _ = [chunk async for chunk in guard.astream_raw([])]
    with pytest.raises(ProbeInconclusive) as exc_info:
        _ = [chunk async for chunk in guard.astream_raw([])]

    assert exc_info.value.stage == "rate_limit"
    assert router.calls == 1
    assert trace.llm_calls == 1
    assert trace.inconclusive_stage == "rate_limit"


def test_probe_router_config_disables_internal_retries_only_for_probe():
    provider = SimpleNamespace(
        model="openrouter/example/model",
        api_key="test-key",
        api_base="https://example.invalid/v1",
        input_token_limit=8000,
        output_token_limit=2000,
        timeout=30,
        retries=5,
        max_retries=5,
        base_backoff_seconds=2.0,
    )

    config = _probe_router_config(provider)

    assert config["model"] == provider.model
    assert config["timeout"] == 30
    assert config["max_retries"] == 0
    assert config["retries"] == 0


def test_probe_request_interval_has_safe_floor_and_honors_lower_rpm():
    with patch(
        "app.services.agy_provider_probe.get_rate_limit_config",
        return_value={"RPM": 60, "RPD": 10000},
    ):
        assert probe_request_interval_seconds("model") == 3.0

    with patch(
        "app.services.agy_provider_probe.get_rate_limit_config",
        return_value={"RPM": 15, "RPD": 10000},
    ):
        assert probe_request_interval_seconds("model") == pytest.approx(4.2)


def test_rate_limit_error_is_inconclusive_instead_of_agentic_failure():
    trace = ProbeTrace(
        inconclusive_stage="rate_limit",
        runtime_error=ProbeInconclusive("rate_limit", "Rate limit ativo; retoma em 20s."),
    )

    checks, failure_stage, error = evaluate_probe_trace(trace)

    assert failure_stage == "rate_limit"
    assert checks["connectivity"] == "not_reached"
    assert checks["first_tool_call"] == "not_reached"
    assert "Rate limit" in error
    assert _inconclusive_stage_from_error(RuntimeError("HTTP 429 Too Many Requests")) == "rate_limit"


def test_rate_limit_after_observed_missing_second_tool_does_not_hide_agentic_failure():
    trace = ProbeTrace(
        llm_calls=3,
        responded_calls=2,
        tool_calls=[ToolObservation(PROBE_TOOL_A, 1, True)],
        tool_results=[(PROBE_TOOL_A, 1)],
        inconclusive_stage="rate_limit",
        runtime_error=ProbeInconclusive("rate_limit", "Rate limit ativo; retoma em 20s."),
    )

    checks, failure_stage, error = evaluate_probe_trace(trace)

    assert failure_stage == "missing_second_tool_call"
    assert checks["continuation_after_tool_result"] == "passed"
    assert checks["second_tool_call"] == "failed"
    assert "Rate limit" in error


@pytest.mark.asyncio
async def test_battery_paces_rounds_and_does_not_penalize_inconclusive_rate_limit():
    class FakeHarness:
        async def run_once(self, _provider, round_number):
            if round_number >= 4:
                return {
                    "round": round_number,
                    "ok": False,
                    "inconclusive": True,
                    "checks": {name: "not_reached" for name in (
                        "connectivity",
                        "first_tool_call",
                        "valid_arguments",
                        "continuation_after_tool_result",
                        "second_tool_call",
                        "terminal_response",
                    )},
                    "llm_calls": 0,
                    "duration_ms": 1,
                    "tokens": None,
                    "failure_stage": "rate_limit",
                    "error": "Rate limit ativo.",
                }
            return {
                "round": round_number,
                "ok": True,
                "inconclusive": False,
                "checks": {name: "passed" for name in (
                    "connectivity",
                    "first_tool_call",
                    "valid_arguments",
                    "continuation_after_tool_result",
                    "second_tool_call",
                    "terminal_response",
                )},
                "llm_calls": 3,
                "duration_ms": 1,
                "tokens": None,
                "failure_stage": None,
                "error": None,
            }

    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    provider = SimpleNamespace(id=1, name="Provider", model="openrouter/example/model")
    service = AGYProviderProbeService(
        FakeHarness(),
        interval_resolver=lambda _model: 2.5,
        sleeper=fake_sleep,
    )

    result = await service.run(provider, 5)

    assert sleeps == [2.5, 2.5, 2.5, 2.5]
    assert result["classification"] == "inconclusive"
    assert result["successes"] == 3
    assert result["failures"] == 0
    assert result["inconclusive_rounds"] == 2
    assert result["request_interval_ms"] == 2500


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["test/deepseek-flash", "test/nemotron"])
@pytest.mark.parametrize("tz", [timezone.utc, None, timezone(timedelta(hours=-3))])
async def test_probe_reports_persisted_timezone_aware_circuit_as_inconclusive(monkeypatch, model, tz):
    """PostgreSQL circuit timestamps must not turn the probe into HTTP 502."""
    from app.llm.circuit_breaker import CircuitBreaker

    now = datetime(2026, 11, 4, 23, 0, tzinfo=timezone.utc)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return now.replace(tzinfo=None)

    monkeypatch.setattr("app.llm.circuit_breaker.datetime", FixedDatetime)
    timestamp = now.astimezone(tz) if tz else now.replace(tzinfo=None)
    provider = SimpleNamespace(
        id=11,
        name="Provider test fixture",
        model=model,
        circuit_state="open",
        circuit_failure_count=3,
        circuit_last_failure_at=timestamp,
        circuit_opened_at=timestamp,
    )
    database = Mock()
    database.query.return_value.filter.return_value.first.return_value = provider
    monkeypatch.setattr("app.db.session.SessionLocal", lambda: database)
    monkeypatch.setattr("app.services.agy_provider_probe.circuit_breaker", CircuitBreaker())

    def forbid_inference(**_kwargs):
        pytest.fail("A blocked probe must not start provider inference")

    service = AGYProviderProbeService(
        AGYProviderProbeHarness(router_factory=forbid_inference),
        interval_resolver=lambda _model: 0,
    )
    result = await service.run(provider, 1)

    assert result["classification"] == "inconclusive"
    assert result["rounds"][0]["failure_stage"] == "circuit_breaker"
    assert result["llm_calls"] == 0
