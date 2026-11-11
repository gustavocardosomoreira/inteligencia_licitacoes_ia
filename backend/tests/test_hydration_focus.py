import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.execution_dependencies import get_authorization_policy
from app.api.hydration_endpoints import get_hydration_coordinator
from app.db.models import Base
from app.db.session import get_db
from app.db.workspace_models import Workspace, WorkspaceCandidate
from app.procurement import ProcurementAcquisition
from app.services.scheduler import HydrationCoordinator, HydrationLifecycle
from app.workspace_core import AuthorizationDenied
from main import app


@pytest.fixture
def focus_api(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'focus.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    with sessions() as db:
        db.add_all([Workspace(id="focused", descricao_necessidade="notebook", criterios_json="{}"),
                    Workspace(id="other", descricao_necessidade="notebook", criterios_json="{}")])
        db.flush()
        candidate = WorkspaceCandidate(workspace_id="focused", numero_controle_pncp="focus-ncp",
                                       tem_resultado=True, es_rank=1)
        db.add(candidate)
        db.commit()
        candidate_id = candidate.id

    class Transport:
        def __init__(self):
            self.calls = []

        def fetch(self, ncp, ref):
            self.calls.append((ncp, ref.key))
            return []

    transport = Transport()
    coordinator = HydrationCoordinator(
        ProcurementAcquisition(transport), session_factory=sessions,
        sleep_fn=lambda _seconds: None,
    )

    def db_session():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_session
    app.dependency_overrides[get_hydration_coordinator] = lambda: coordinator
    try:
        with TestClient(app) as client:
            yield client, coordinator, transport, candidate_id
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_hydration_coordinator, None)
        app.dependency_overrides.pop(get_authorization_policy, None)
        coordinator.stop()
        engine.dispose()


def test_focus_endpoint_is_local_and_closing_clears_only_the_expected_candidate(focus_api):
    client, coordinator, transport, candidate_id = focus_api
    url = f"/api/workspace/focused/candidate/{candidate_id}/hydration-focus"
    assert client.put(url, json={"active": True}).json() == {"updated": True}
    assert transport.calls == []
    assert coordinator.snapshot().state is HydrationLifecycle.IDLE_COMPLETE
    assert coordinator.snapshot().session_id is None
    assert client.put(url, json={"active": False}).json() == {"updated": True}
    assert client.put(url, json={"active": False}).json() == {"updated": False}


def test_focus_endpoint_rejects_candidate_outside_the_workspace(focus_api):
    client, coordinator, transport, candidate_id = focus_api
    url = f"/api/workspace/other/candidate/{candidate_id}/hydration-focus"
    assert client.put(url, json={"active": True}).status_code == 404
    assert transport.calls == []
    assert not coordinator.clear_candidate_focus("other", candidate_id)


def test_focus_endpoint_checks_authorization_before_updating_selection(focus_api):
    client, coordinator, transport, candidate_id = focus_api

    class Deny:
        def authorize(self, *args, **kwargs):
            raise AuthorizationDenied("denied")

    app.dependency_overrides[get_authorization_policy] = lambda: Deny()
    url = f"/api/workspace/focused/candidate/{candidate_id}/hydration-focus"
    assert client.put(url, json={"active": True}).status_code == 403
    assert not coordinator.clear_candidate_focus("focused", candidate_id)
    assert transport.calls == []
