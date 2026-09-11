import pytest

from app.services.agy_provider_probe import (
    EXPECTED_TERMINAL,
    PROBE_TOOL_A,
    PROBE_TOOL_B,
    ProbeLimitExceeded,
    ProbeTrace,
    ToolObservation,
    _ProbeRouterGuard,
    evaluate_probe_trace,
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
