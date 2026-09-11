from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from typing import Iterator, Optional, Protocol


logger = logging.getLogger("app.integrations.pncp.observability")


@dataclass(frozen=True)
class PNCPEvent:
    event: str
    operation: Optional[str] = None
    resource_kind: Optional[str] = None
    execution_class: Optional[str] = None
    cache_outcome: Optional[str] = None
    attempt: Optional[int] = None
    max_attempts: Optional[int] = None
    outcome: Optional[str] = None
    status_code: Optional[int] = None
    error_category: Optional[str] = None
    retryable: Optional[bool] = None
    latency_ms: Optional[int] = None
    cooldown_wait_ms: Optional[int] = None
    retry_after_used: Optional[bool] = None
    recovered_retry: Optional[bool] = None
    resource_state: Optional[str] = None
    correlation_id: Optional[str] = None

    def to_dict(self) -> dict[str, object]:
        return {key: value for key, value in asdict(self).items() if value is not None}


class PNCPEventSink(Protocol):
    def emit(self, event: PNCPEvent) -> None: ...


class LoggingPNCPEventSink:
    """Production adapter that writes one sanitized JSON object per event."""

    def emit(self, event: PNCPEvent) -> None:
        logger.info(
            json.dumps(event.to_dict(), ensure_ascii=False, separators=(",", ":"))
        )


class MemoryPNCPEventRecorder:
    """Replaceable test adapter with no external side effects."""

    def __init__(self) -> None:
        self.events: list[PNCPEvent] = []

    def emit(self, event: PNCPEvent) -> None:
        self.events.append(event)


@dataclass(frozen=True)
class PNCPObservationContext:
    correlation_id: Optional[str] = None
    resource_kind: Optional[str] = None
    execution_class: Optional[str] = None
    operation: Optional[str] = None


_observation_context: ContextVar[PNCPObservationContext] = ContextVar(
    "pncp_observation_context",
    default=PNCPObservationContext(),
)
_default_sink: PNCPEventSink = LoggingPNCPEventSink()


def get_pncp_observation_context() -> PNCPObservationContext:
    return _observation_context.get()


def get_default_pncp_event_sink() -> PNCPEventSink:
    return _default_sink


def emit_pncp_event(sink: PNCPEventSink, event: PNCPEvent) -> None:
    """Telemetry is best-effort and must never change PNCP behavior."""
    try:
        sink.emit(event)
    except Exception:
        logger.warning("PNCP observability sink failed")


@contextmanager
def bind_pncp_observation(
    *,
    correlation_id: Optional[str] = None,
    resource_kind: Optional[str] = None,
    execution_class: Optional[str] = None,
    operation: Optional[str] = None,
) -> Iterator[None]:
    current = _observation_context.get()
    token = _observation_context.set(
        PNCPObservationContext(
            correlation_id=correlation_id or current.correlation_id,
            resource_kind=resource_kind or current.resource_kind,
            execution_class=execution_class or current.execution_class,
            operation=operation or current.operation,
        )
    )
    try:
        yield
    finally:
        _observation_context.reset(token)
