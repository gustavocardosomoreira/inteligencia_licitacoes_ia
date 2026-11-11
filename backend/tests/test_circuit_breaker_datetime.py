"""Circuit breaker behavior with PostgreSQL and legacy SQLite timestamps."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.llm.circuit_breaker import CircuitBreaker


NOW = datetime(2026, 11, 4, 23, 0, tzinfo=timezone.utc)


@pytest.fixture
def persisted_circuit(monkeypatch):
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

        @classmethod
        def utcnow(cls):
            return NOW.replace(tzinfo=None)

    provider = SimpleNamespace(
        model="test/timezone-provider",
        circuit_state="closed",
        circuit_failure_count=1,
        circuit_last_failure_at=NOW - timedelta(seconds=10),
        circuit_opened_at=None,
    )
    database = Mock()
    database.query.return_value.filter.return_value.first.return_value = provider
    monkeypatch.setattr("app.db.session.SessionLocal", lambda: database)
    monkeypatch.setattr("app.llm.circuit_breaker.datetime", FixedDatetime)
    return CircuitBreaker(), provider


def stored_time(value, representation):
    if representation == "naive":
        return value.replace(tzinfo=None)
    if representation == "offset":
        return value.astimezone(timezone(timedelta(hours=-3)))
    return value


@pytest.mark.parametrize("representation", ["utc", "naive", "offset"])
def test_reloaded_recent_failure_counts_towards_opening_circuit(persisted_circuit, representation):
    circuit, provider = persisted_circuit
    provider.circuit_last_failure_at = stored_time(provider.circuit_last_failure_at, representation)

    circuit.record_failure(provider.model)
    assert circuit.should_allow_request(provider.model) == (True, "closed", None)
    circuit.record_failure(provider.model)
    assert circuit.should_allow_request(provider.model) == (False, "open", 60.0)


@pytest.mark.parametrize("representation", ["utc", "naive", "offset"])
@pytest.mark.parametrize("elapsed, expected", [(10, (False, "open", 50.0)), (65, (True, "half_open", None))])
def test_reloaded_circuit_respects_cooldown(persisted_circuit, representation, elapsed, expected):
    circuit, provider = persisted_circuit
    provider.circuit_state = "open"
    provider.circuit_opened_at = stored_time(NOW - timedelta(seconds=elapsed), representation)

    assert circuit.should_allow_request(provider.model) == expected


@pytest.mark.parametrize("representation", ["utc", "naive", "offset"])
def test_failure_outside_window_does_not_prematurely_block_provider(persisted_circuit, representation):
    circuit, provider = persisted_circuit
    provider.circuit_failure_count = 2
    provider.circuit_last_failure_at = stored_time(NOW - timedelta(seconds=301), representation)

    circuit.record_failure(provider.model)
    assert circuit.should_allow_request(provider.model) == (True, "closed", None)
    circuit.record_failure(provider.model)
    assert circuit.should_allow_request(provider.model) == (True, "closed", None)
    circuit.record_failure(provider.model)
    assert circuit.should_allow_request(provider.model) == (False, "open", 60.0)


def test_reloaded_half_open_can_close_on_success_or_reopen_on_failure(persisted_circuit):
    circuit, provider = persisted_circuit
    provider.circuit_state = "open"
    provider.circuit_opened_at = NOW - timedelta(seconds=65)

    assert circuit.should_allow_request(provider.model) == (True, "half_open", None)
    circuit.record_failure(provider.model)
    assert circuit.should_allow_request(provider.model) == (False, "open", 60.0)
    circuit.record_success(provider.model)
    assert circuit.should_allow_request(provider.model) == (True, "closed", None)
