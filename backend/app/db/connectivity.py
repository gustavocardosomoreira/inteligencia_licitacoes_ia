"""Bounded connection acquisition; this module never replays SQL or business work."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import random
import time

import psycopg


class DatabaseUnavailable(psycopg.OperationalError):
    """The database did not become reachable within the caller's budget."""


_deadline: ContextVar[float | None] = ContextVar('database_connection_deadline', default=None)


@contextmanager
def connection_budget(seconds: float):
    """Share one acquisition deadline across nested adapters in a work unit."""
    current = _deadline.get()
    deadline = time.monotonic() + seconds
    token = _deadline.set(min(current, deadline) if current is not None else deadline)
    try:
        yield
    finally:
        _deadline.reset(token)


def transient_database_error(exc: BaseException) -> bool:
    pending: list[BaseException] = [exc]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))

        original = getattr(current, 'orig', current)
        if original is not current and isinstance(original, BaseException):
            pending.append(original)

        code = getattr(original, 'sqlstate', None)
        if code:
            if code.startswith('08') or code in {'57P01', '57P02', '57P03', '53300'}:
                return True
            continue
        if isinstance(original, psycopg.OperationalError):
            message = str(original).lower()
            if not any(word in message for word in (
                'password authentication', 'certificate verify',
                'invalid sslmode', 'invalid connection option',
                'no pg_hba.conf entry',
            )):
                return True

        cause = getattr(current, '__cause__', None)
        if isinstance(cause, BaseException):
            pending.append(cause)
    return False


def connect_postgres(
    database_url: str, *, budget_seconds: float | None = None,
    connector=None, clock=time.monotonic, sleeper=time.sleep, jitter=random.random,
    **options,
):
    """Open a DBAPI connection, retrying only pre-transaction transport failures.

    The supplied connector must only acquire a connection, never execute user SQL.
    Authentication/configuration failures are returned immediately. Failed queries
    and uncertain commits are deliberately outside this interface.
    """
    connect = connector or psycopg.connect
    shared_deadline = _deadline.get()
    deadline = clock() + (5.0 if budget_seconds is None else budget_seconds)
    if shared_deadline is not None:
        deadline = shared_deadline if budget_seconds is None else min(deadline, shared_deadline)
    delay = 0.25
    last_error = None
    url = database_url.replace('postgresql+psycopg://', 'postgresql://', 1)
    while True:
        remaining = deadline - clock()
        if remaining < 1:
            raise DatabaseUnavailable('Database connection temporarily unavailable') from last_error
        attempt_options = dict(options, connect_timeout=min(3, int(remaining)))
        try:
            return connect(url, **attempt_options)
        except psycopg.Error as exc:
            if not transient_database_error(exc):
                raise
            last_error = exc
        remaining = deadline - clock()
        if remaining < 1:
            raise DatabaseUnavailable('Database connection temporarily unavailable') from last_error
        sleeper(min(delay + jitter() * 0.1, remaining))
        delay = min(delay * 2, 1.0)
