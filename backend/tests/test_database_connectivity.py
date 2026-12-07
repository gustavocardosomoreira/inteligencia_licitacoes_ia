import psycopg
import pytest

from app.db.connectivity import (
    DatabaseUnavailable,
    connect_postgres,
    transient_database_error,
)
from app.runtime_coordination import CoordinationUnavailable


def test_cold_database_retries_connection_before_any_work():
    now = [0.0]
    sentinel = object()
    attempts = []

    def connect(url, **options):
        attempts.append(options['connect_timeout'])
        if len(attempts) == 1:
            raise psycopg.OperationalError('connection refused')
        return sentinel

    result = connect_postgres(
        'postgresql://test', connector=connect, clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay), jitter=lambda: 0,
    )

    assert result is sentinel
    assert len(attempts) == 2


def test_invalid_credentials_are_not_retried():
    attempts = []

    def connect(*args, **kwargs):
        attempts.append(1)
        raise psycopg.errors.InvalidPassword('invalid password')

    with pytest.raises(psycopg.errors.InvalidPassword):
        connect_postgres('postgresql://test', connector=connect)
    assert len(attempts) == 1


def test_outage_has_finite_budget_without_executing_sql():
    now = [0.0]

    def connect(*args, **kwargs):
        now[0] += kwargs['connect_timeout']
        raise psycopg.OperationalError('connection refused')

    with pytest.raises(DatabaseUnavailable):
        connect_postgres('postgresql://test', budget_seconds=5, connector=connect,
                         clock=lambda: now[0], jitter=lambda: 0,
                         sleeper=lambda delay: now.__setitem__(0, now[0] + delay))
    assert now[0] <= 5


def test_transient_database_error_unwraps_coordination_cause():
    database_error = psycopg.OperationalError('connection refused')
    try:
        raise CoordinationUnavailable('coordination failed') from database_error
    except CoordinationUnavailable as exc:
        assert transient_database_error(exc) is True


def test_transient_database_error_does_not_promote_wrapped_configuration_error():
    database_error = psycopg.errors.InvalidPassword('password authentication failed')
    try:
        raise CoordinationUnavailable('coordination failed') from database_error
    except CoordinationUnavailable as exc:
        assert transient_database_error(exc) is False
