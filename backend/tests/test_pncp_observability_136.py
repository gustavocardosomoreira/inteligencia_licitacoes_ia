import json
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.integrations.pncp import PNCPClient
from app.integrations.pncp_observability import (
    MemoryPNCPEventRecorder,
    bind_pncp_observation,
)
from app.procurement import ExecutionClass, ProcurementAcquisition, ResourceKind
from app.procurement.transport import PNCPMetadataTransport


NCP = "00000000000191-1-000001/2026"


class FakeMonotonicClock:
    def __init__(self, value=0.0):
        self.value = value

    def __call__(self):
        return self.value

    def sleep(self, seconds):
        self.value += seconds


@pytest.fixture(autouse=True)
def reset_pncp_cooldown():
    PNCPClient._cooldown_until = 0.0
    yield
    PNCPClient._cooldown_until = 0.0


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'observability.sqlite'}")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def test_acquisition_remote_success_and_cache_hit_share_sanitized_contract(sessions):
    recorder = MemoryPNCPEventRecorder()
    monotonic = FakeMonotonicClock()
    response = MagicMock(status_code=200)
    response.raise_for_status.return_value = None
    response.json.return_value = {"objetoCompra": "conteudo que nao deve ir para evento"}
    client = PNCPClient(
        max_attempts=1,
        clock=monotonic,
        sleeper=monotonic.sleep,
        event_sink=recorder,
    )
    client.pncp_session = MagicMock()
    client.pncp_session.request.return_value = response
    correlations = iter(["corr-remote", "corr-cache"])
    acquisition = ProcurementAcquisition(
        PNCPMetadataTransport(client),
        clock=lambda: datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc),
        elapsed_clock=monotonic,
        correlation_id_factory=lambda: next(correlations),
        event_sink=recorder,
    )

    with sessions() as db:
        remote = acquisition.hydrate(
            db,
            NCP,
            [ResourceKind.METADATA],
            execution_class=ExecutionClass.ACTIVE_BACKGROUND,
        )
        cached = acquisition.hydrate(
            db,
            NCP,
            [ResourceKind.METADATA],
            execution_class=ExecutionClass.FOREGROUND,
        )

    assert remote.get(ResourceKind.METADATA).from_cache is False
    assert cached.get(ResourceKind.METADATA).from_cache is True

    remote_attempt = next(event for event in recorder.events if event.event == "pncp.remote.attempt")
    acquisitions = [event for event in recorder.events if event.event == "pncp.acquisition.completed"]
    assert remote_attempt.operation == "metadata"
    assert remote_attempt.resource_kind == "metadata"
    assert remote_attempt.execution_class == "active_background"
    assert remote_attempt.correlation_id == "corr-remote"
    assert remote_attempt.outcome == "success"
    assert remote_attempt.status_code == 200

    assert [(event.cache_outcome, event.correlation_id) for event in acquisitions] == [
        ("miss", "corr-remote"),
        ("hit", "corr-cache"),
    ]
    assert acquisitions[0].resource_state == "fresh"
    assert acquisitions[0].execution_class == "active_background"
    assert acquisitions[1].execution_class == "foreground"

    serialized = json.dumps([event.to_dict() for event in recorder.events])
    assert NCP not in serialized
    assert "objetoCompra" not in serialized
    assert "conteudo que nao deve ir para evento" not in serialized
    assert "pncp.gov.br" not in serialized


def test_background_retry_recovered_emits_attempt_sequence_without_changing_backoff():
    recorder = MemoryPNCPEventRecorder()
    monotonic = FakeMonotonicClock(10.0)
    response = MagicMock(status_code=200)
    response.raise_for_status.return_value = None
    session = MagicMock()
    session.request.side_effect = [requests.exceptions.Timeout("private-timeout"), response]
    client = PNCPClient(
        max_attempts=2,
        clock=monotonic,
        sleeper=monotonic.sleep,
        event_sink=recorder,
    )

    with bind_pncp_observation(
        correlation_id="corr-retry",
        resource_kind="items",
        execution_class="background",
        operation="items",
    ):
        result = client._request_with_retry(session, "GET", "https://example.test/private?q=secret")

    assert result is response
    assert monotonic.value == 10.5
    attempts = [event for event in recorder.events if event.event == "pncp.remote.attempt"]
    assert [(event.attempt, event.outcome, event.retryable) for event in attempts] == [
        (1, "retry", True),
        (2, "success", False),
    ]
    assert all(event.correlation_id == "corr-retry" for event in attempts)
    assert all(event.operation == "items" for event in attempts)


def test_retry_after_emits_scheduled_and_waited_cooldown_deterministically():
    recorder = MemoryPNCPEventRecorder()
    monotonic = FakeMonotonicClock()
    response_429 = MagicMock(status_code=429, headers={"Retry-After": "3"})
    response_429.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=response_429
    )
    response_200 = MagicMock(status_code=200)
    response_200.raise_for_status.return_value = None
    session = MagicMock()
    session.request.side_effect = [response_429, response_200]
    client = PNCPClient(
        max_attempts=2,
        clock=monotonic,
        sleeper=monotonic.sleep,
        event_sink=recorder,
    )

    result = client._request_with_retry(
        session,
        "GET",
        "https://pncp.gov.br/api/pncp/v1/orgaos/hidden/compras/2026/1/itens",
    )

    assert result is response_200
    assert monotonic.value == 3.0
    cooldowns = [event for event in recorder.events if event.event == "pncp.remote.cooldown"]
    assert [(event.outcome, event.cooldown_wait_ms, event.status_code) for event in cooldowns] == [
        ("scheduled", 3000, 429),
        ("waited", 3000, None),
    ]
    attempts = [event for event in recorder.events if event.event == "pncp.remote.attempt"]
    assert [(event.attempt, event.outcome, event.status_code) for event in attempts] == [
        (1, "retry", 429),
        (2, "success", 200),
    ]


def test_terminal_failure_is_categorized_and_sensitive_exception_text_is_not_recorded():
    recorder = MemoryPNCPEventRecorder()
    monotonic = FakeMonotonicClock()
    session = MagicMock()
    secret = "https://pncp.gov.br/api/search/?q=secret-token"
    session.request.side_effect = requests.exceptions.ConnectionError(secret)
    client = PNCPClient(
        max_attempts=2,
        clock=monotonic,
        sleeper=monotonic.sleep,
        event_sink=recorder,
    )

    with pytest.raises(requests.exceptions.ConnectionError):
        client._request_with_retry(session, "GET", secret)

    attempts = [event for event in recorder.events if event.event == "pncp.remote.attempt"]
    assert [(event.attempt, event.outcome, event.error_category) for event in attempts] == [
        (1, "retry", "connection"),
        (2, "terminal_failure", "connection"),
    ]
    serialized = json.dumps([event.to_dict() for event in recorder.events])
    assert "secret-token" not in serialized
    assert "https://" not in serialized


def test_terminal_transport_failure_produces_failed_resource_without_sensitive_error(sessions):
    recorder = MemoryPNCPEventRecorder()
    monotonic = FakeMonotonicClock()
    client = PNCPClient(
        max_attempts=1,
        clock=monotonic,
        sleeper=monotonic.sleep,
        event_sink=recorder,
    )
    client.pncp_session = MagicMock()
    client.pncp_session.request.side_effect = requests.exceptions.ConnectionError(
        "https://pncp.gov.br/private?token=secret"
    )
    acquisition = ProcurementAcquisition(
        PNCPMetadataTransport(client),
        clock=lambda: datetime(2026, 9, 10, 12, 0, tzinfo=timezone.utc),
        elapsed_clock=monotonic,
        correlation_id_factory=lambda: "corr-terminal",
        event_sink=recorder,
    )

    with sessions() as db:
        result = acquisition.hydrate(db, NCP, [ResourceKind.METADATA])

    metadata = result.get(ResourceKind.METADATA)
    assert metadata.state.value == "failed"
    assert metadata.error == (
        "Falha ao buscar metadados PNCP por ambas as rotas: "
        "transport:connection; transport:connection"
    )
    acquisition_event = next(
        event
        for event in recorder.events
        if event.event == "pncp.acquisition.completed"
    )
    assert acquisition_event.outcome == "failure"
    assert acquisition_event.resource_state == "failed"
    assert acquisition_event.correlation_id == "corr-terminal"
    serialized = json.dumps([event.to_dict() for event in recorder.events])
    assert "token=secret" not in serialized
    assert "https://" not in serialized


def test_public_search_failure_returns_sanitized_error_value():
    recorder = MemoryPNCPEventRecorder()
    client = PNCPClient(max_attempts=1, event_sink=recorder)
    client.search_session = MagicMock()
    client.search_session.request.side_effect = requests.exceptions.ConnectionError(
        "https://pncp.gov.br/api/search/?q=private-query"
    )

    result = client.buscar_contratacoes_por_texto("private-query")

    assert result == {"items": [], "total": 0, "error": "pncp_request_failed"}
