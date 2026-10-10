import importlib
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.hydration_endpoints import get_hydration_coordinator
from app.api.workspace_endpoints import get_candidate_dossier_cases
from app.candidate_dossier import CandidateDossierCases
from app.db.models import Base, CacheContratacao
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import ProcurementAcquisition, ResourceKind
from app.services.scheduler import (
    HydrationCoordinator,
    HydrationLifecycle,
    HydrationSnapshot,
    HydrationWakeAcknowledgement,
    HydrationWakeStatus,
)
from main import app


class ObservedWaitCondition(threading.Condition):
    def __init__(self):
        super().__init__()
        self.wait_started = threading.Event()
        self.foreground_registered = threading.Event()

    def __enter__(self):
        result = super().__enter__()
        if threading.current_thread().name not in {
            "MainThread",
            "metadata-hydration-drain",
        }:
            self.foreground_registered.set()
        return result

    def wait(self, timeout=None):
        self.wait_started.set()
        return super().wait(timeout)


class StubCoordinator:
    def __init__(self):
        self.wake_calls = []
        self.wake_result = HydrationWakeAcknowledgement(
            HydrationWakeStatus.ALREADY_RUNNING,
            HydrationLifecycle.DRAINING,
            "drain-171",
        )
        self.snapshot_result = HydrationSnapshot(
            HydrationLifecycle.IDLE_DEFERRED,
            "drain-171",
        )

    def wake(self, *, reason, active_workspace_id=None):
        self.wake_calls.append((reason, active_workspace_id))
        return self.wake_result

    def snapshot(self):
        return self.snapshot_result


@pytest.mark.parametrize(
    ("status", "state"),
    [
        (HydrationWakeStatus.STARTED, HydrationLifecycle.DRAINING),
        (HydrationWakeStatus.ALREADY_RUNNING, HydrationLifecycle.DRAINING),
        (HydrationWakeStatus.IDLE, HydrationLifecycle.IDLE_COMPLETE),
    ],
)
def test_wake_endpoint_returns_bounded_acknowledgement_for_all_statuses(status, state):
    coordinator = StubCoordinator()
    coordinator.wake_result = HydrationWakeAcknowledgement(
        status,
        state,
        "drain-171",
    )
    app.dependency_overrides[get_hydration_coordinator] = lambda: coordinator
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/hydration/wake",
                json={
                    "reason": "frontend",
                    "active_workspace_id": "ws-open-171",
                },
            )
    finally:
        app.dependency_overrides.pop(get_hydration_coordinator, None)

    assert response.status_code == 200
    assert response.json() == {
        "acknowledgement": status.value,
        "lifecycle_state": state.value,
        "drain_session_id": "drain-171",
    }
    assert coordinator.wake_calls == [("frontend", "ws-open-171")]


@pytest.mark.parametrize(
    "state",
    [
        HydrationLifecycle.DRAINING,
        HydrationLifecycle.IDLE_COMPLETE,
        HydrationLifecycle.IDLE_DEFERRED,
    ],
)
def test_status_endpoint_projects_public_lifecycle_without_private_state(state):
    coordinator = StubCoordinator()
    coordinator.snapshot_result = HydrationSnapshot(state, "drain-171")
    app.dependency_overrides[get_hydration_coordinator] = lambda: coordinator
    try:
        with TestClient(app) as client:
            response = client.get("/api/hydration/status")
    finally:
        app.dependency_overrides.pop(get_hydration_coordinator, None)

    assert response.status_code == 200
    assert response.json() == {
        "lifecycle_state": state.value,
        "drain_session_id": "drain-171",
    }


def test_application_startup_real_foreground_path_resumes_background_and_reaches_idle(
    tmp_path,
    monkeypatch,
):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'hydration-e2e-171.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    sessions = sessionmaker(bind=engine)
    workspace_id = "ws-e2e-171"
    ncp = "00000000000191-1-000171/2026"
    with sessions() as db:
        workspace = Workspace(
            id=workspace_id,
            descricao_necessidade="notebook",
            criterios_json="{}",
            modo_operacao="pesquisa_precos",
        )
        candidate = WorkspaceCandidate(
            workspace_id=workspace_id,
            numero_controle_pncp=ncp,
            title="Notebook",
            description="Notebook corporativo",
            tem_resultado=True,
            es_rank=1,
        )
        db.add_all([workspace, candidate])
        db.commit()
        candidate_id = candidate.id

    background_started = threading.Event()
    release_background = threading.Event()
    foreground_started = threading.Event()
    release_foreground = threading.Event()
    background_next_started = threading.Event()

    class E2ETransport:
        def __init__(self):
            self.calls = []
            self.lock = threading.Lock()

        def fetch(self, numero_controle_pncp, ref):
            with self.lock:
                self.calls.append((threading.current_thread().name, ref.key))
            if ref.kind is ResourceKind.METADATA:
                background_started.set()
                assert release_background.wait(timeout=3)
                return {"objetoCompra": "background"}
            if (
                threading.current_thread().name != "metadata-hydration-drain"
                and ref.kind is ResourceKind.ITEMS
            ):
                foreground_started.set()
                assert release_foreground.wait(timeout=3)
                return []
            if (
                threading.current_thread().name == "metadata-hydration-drain"
                and ref.kind is ResourceKind.ITEMS
            ):
                background_next_started.set()
            return []

    transport = E2ETransport()
    acquisition = ProcurementAcquisition(transport)
    observed_condition = ObservedWaitCondition()
    acquisition._admission._condition = observed_condition
    coordinator = HydrationCoordinator(
        procurement_acquisition=acquisition,
        session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    def override_db():
        db = sessions()
        try:
            yield db
        finally:
            db.close()

    dossier_cases = CandidateDossierCases(procurement_acquisition=acquisition)
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_candidate_dossier_cases] = lambda: dossier_cases

    main_module = importlib.import_module("main")
    scheduler_module = importlib.import_module("app.services.scheduler")
    monkeypatch.setenv("E2E_TEST_MODE", "0")
    monkeypatch.setattr(main_module, "validate_agy_storage_configuration", lambda: None)
    monkeypatch.setattr(main_module, "inicializar_banco", lambda: None)
    monkeypatch.setattr(main_module, "scheduler", coordinator)
    monkeypatch.setattr(scheduler_module, "scheduler", coordinator)

    response_box = {}
    try:
        with TestClient(app) as client:
            assert background_started.wait(timeout=3)
            opened = client.get(f"/api/workspace/{workspace_id}")
            assert opened.status_code == 200

            def request_candidate_detail():
                response_box["response"] = client.get(
                    f"/api/workspace/{workspace_id}/candidate/{candidate_id}"
                )

            foreground = threading.Thread(target=request_candidate_detail)
            foreground.start()
            assert observed_condition.foreground_registered.wait(timeout=3)
            release_background.set()
            assert foreground_started.wait(timeout=3)
            assert observed_condition.wait_started.wait(timeout=3)
            assert not background_next_started.is_set()

            release_foreground.set()
            foreground.join(timeout=5)
            assert not foreground.is_alive()
            assert response_box["response"].status_code == 200
            assert coordinator.wait_for_idle(timeout=5)
            assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    finally:
        release_background.set()
        release_foreground.set()
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_candidate_dossier_cases, None)

    with sessions() as db:
        cached = db.query(CacheContratacao).filter_by(numero_controle_pncp=ncp).all()
    assert len(cached) == 5
    assert len({row.source_type for row in cached}) == 5
    assert [key for _thread, key in transport.calls].count("metadata") == 1
