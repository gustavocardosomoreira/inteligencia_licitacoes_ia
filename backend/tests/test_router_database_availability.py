import litellm
import pytest

from app.llm import router as router_module
from app.llm.router import RouterLLM


def _router(monkeypatch):
    router = RouterLLM(models_config=[{
        "model": "openai/db-availability-probe",
        "api_key": "test-key",
        "max_retries": 0,
        "timeout": 1,
    }])
    monkeypatch.setattr(
        "app.llm.router.circuit_breaker.should_allow_request",
        lambda _model: (True, "closed", None),
    )
    monkeypatch.setattr(
        "app.llm.router.circuit_breaker.record_success", lambda _model: None
    )
    monkeypatch.setattr(
        "app.llm.router.check_model_rate_limit", lambda _model: (False, None, None)
    )
    return router


def test_provider_database_failure_blocks_static_fallback_and_paid_call(monkeypatch):
    router = _router(monkeypatch)
    provider_calls = 0

    def unavailable_session():
        raise RuntimeError("database waking")

    def completion(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        raise AssertionError("provider must not be called without authoritative config")

    monkeypatch.setattr("app.db.session.SessionLocal", unavailable_session)
    monkeypatch.setattr(litellm, "completion", completion)

    with pytest.raises(RuntimeError, match="database waking"):
        router.invoke("probe")

    assert provider_calls == 0


def test_log_database_failure_after_success_does_not_replay_provider(monkeypatch):
    router = _router(monkeypatch)
    provider_calls = 0

    monkeypatch.setattr(
        RouterLLM, "_get_active_configs", lambda self: self.models_config
    )
    monkeypatch.setattr(RouterLLM, "_create_log_entry", lambda *_args, **_kwargs: 17)

    def unavailable_session():
        raise RuntimeError("log database unavailable")

    def completion(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        return litellm.ModelResponse(
            model="openai/db-availability-probe",
            choices=[{"message": {"role": "assistant", "content": "ok"}}],
        )

    monkeypatch.setattr("app.db.session.SessionLocal", unavailable_session)
    monkeypatch.setattr(litellm, "completion", completion)
    monkeypatch.setattr(litellm, "completion_cost", lambda **_kwargs: 0.0)

    response = router.invoke("probe")

    assert response.content == "ok"
    assert provider_calls == 1


def test_rate_limit_database_failure_blocks_paid_call(monkeypatch):
    real_check = router_module.check_model_rate_limit
    router = _router(monkeypatch)
    provider_calls = 0

    monkeypatch.setattr(
        RouterLLM, "_get_active_configs", lambda self: self.models_config
    )
    monkeypatch.setattr(RouterLLM, "_create_log_entry", lambda *_args, **_kwargs: 17)
    monkeypatch.setattr(RouterLLM, "_update_log_entry", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(router_module, "check_model_rate_limit", real_check)

    def unavailable_session():
        raise RuntimeError("rate-limit database waking")

    def completion(**_kwargs):
        nonlocal provider_calls
        provider_calls += 1
        raise AssertionError("provider must not be called when rate-limit state is unavailable")

    monkeypatch.setattr("app.db.session.SessionLocal", unavailable_session)
    monkeypatch.setattr(litellm, "completion", completion)

    with pytest.raises(RuntimeError, match="rate-limit database waking"):
        router.invoke("probe")

    assert provider_calls == 0
