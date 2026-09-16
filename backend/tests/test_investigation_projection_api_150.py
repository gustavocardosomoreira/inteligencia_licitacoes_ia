from fastapi.testclient import TestClient

from app.api.execution_dependencies import get_execution_context
from app.api.workspace_endpoints import (
    get_investigation_cases,
    get_investigation_projection_service,
)
from app.db.session import get_db
from app.investigation import InvestigationLifecycleStatus
from app.workspace_core import AuthorizationDenied, ExecutionContext


class _ProjectionServiceFake:
    def __init__(self) -> None:
        self.calls = []

    def list_investigations(self, _db, context, *, workspace_id):
        self.calls.append(("list", context, workspace_id))
        return [
            {
                "id": "investigation-150",
                "question": "Qual contratação sustenta a conclusão?",
                "status": "active",
                "candidate_count": 2,
            }
        ]

    def trajectory_inspection_by_id(self, _db, context, *, workspace_id, trajectory_id):
        self.calls.append(("trajectory", context, workspace_id, trajectory_id))
        if trajectory_id == "missing":
            raise ValueError("Trajetória não encontrada")
        return {
            "investigation_id": "investigation-150",
            "question": "Qual contratação sustenta a conclusão?",
            "trajectory": {"id": trajectory_id},
            "activity": [],
        }

    def research_artifact(
        self,
        _db,
        context,
        *,
        workspace_id,
        investigation_id,
        scope_snapshot_id=None,
    ):
        self.calls.append(
            (
                "artifact",
                context,
                workspace_id,
                investigation_id,
                scope_snapshot_id,
            )
        )
        if investigation_id == "missing":
            raise ValueError("Investigation não encontrada")
        return {
            "investigation_id": investigation_id,
            "selected_scope_id": scope_snapshot_id,
            "question": "Qual contratação sustenta a conclusão?",
            "syntheses": [],
        }


class _InvestigationCasesFake:
    def __init__(self) -> None:
        self.calls = []

    def finish(self, _db, context, request):
        self.calls.append((context, request))
        if request.investigation_id == "forbidden":
            raise AuthorizationDenied("negado pelo teste")
        if request.investigation_id == "missing":
            raise ValueError("Investigation missing não encontrada")
        if request.status is InvestigationLifecycleStatus.OPEN:
            raise ValueError("finish exige um lifecycle terminal")
        return {
            "id": request.investigation_id,
            "workspace_id": request.workspace_id,
            "status": request.status.value,
            "completion_reason": request.completion_reason,
        }


def _client(fake, investigation_cases=None):
    from main import app

    app.dependency_overrides[get_db] = lambda: object()
    app.dependency_overrides[get_execution_context] = lambda: ExecutionContext.http("ws-150")
    app.dependency_overrides[get_investigation_projection_service] = lambda: fake
    if investigation_cases is not None:
        app.dependency_overrides[get_investigation_cases] = lambda: investigation_cases
    return app, TestClient(app)


def test_read_only_investigation_projection_routes_use_workspace_execution_context():
    fake = _ProjectionServiceFake()
    app, client = _client(fake)
    try:
        investigations = client.get("/api/workspace/ws-150/investigations")
        trajectory = client.get(
            "/api/workspace/ws-150/investigation-trajectories/trajectory-public-150"
        )
        artifact = client.get(
            "/api/workspace/ws-150/investigations/investigation-150/artifact",
            params={"scope_snapshot_id": "scope-historical-150"},
        )
    finally:
        app.dependency_overrides.clear()

    assert investigations.status_code == 200
    assert investigations.json()[0]["id"] == "investigation-150"
    assert trajectory.status_code == 200
    assert trajectory.json()["trajectory"]["id"] == "trajectory-public-150"
    assert artifact.status_code == 200
    assert artifact.json()["selected_scope_id"] == "scope-historical-150"
    assert all(call[2] == "ws-150" for call in fake.calls)
    assert all(call[1].origin.value == "http" for call in fake.calls)


def test_read_only_investigation_projection_routes_map_missing_resources_to_404():
    fake = _ProjectionServiceFake()
    app, client = _client(fake)
    try:
        trajectory = client.get(
            "/api/workspace/ws-150/investigation-trajectories/missing"
        )
        artifact = client.get(
            "/api/workspace/ws-150/investigations/missing/artifact"
        )
    finally:
        app.dependency_overrides.clear()

    assert trajectory.status_code == 404
    assert artifact.status_code == 404


def test_investigation_finish_route_exposes_completed_and_cancelled_lifecycle():
    projection = _ProjectionServiceFake()
    cases = _InvestigationCasesFake()
    app, client = _client(projection, cases)
    try:
        completed = client.post(
            "/api/workspace/ws-150/investigations/investigation-150/finish",
            json={
                "status": "completed",
                "completion_reason": "Escopo investigado e registrado.",
            },
        )
        cancelled = client.post(
            "/api/workspace/ws-150/investigations/investigation-cancelled/finish",
            json={
                "status": "cancelled",
                "completion_reason": "Cancelada explicitamente pelo usuário.",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert [call[1].workspace_id for call in cases.calls] == ["ws-150", "ws-150"]
    assert [call[1].investigation_id for call in cases.calls] == [
        "investigation-150",
        "investigation-cancelled",
    ]
    assert all(call[0].origin.value == "http" for call in cases.calls)


def test_investigation_finish_route_preserves_authorization_scope_and_validation_errors():
    projection = _ProjectionServiceFake()
    cases = _InvestigationCasesFake()
    app, client = _client(projection, cases)
    try:
        forbidden = client.post(
            "/api/workspace/ws-150/investigations/forbidden/finish",
            json={"status": "cancelled", "completion_reason": "Pedido do usuário."},
        )
        missing = client.post(
            "/api/workspace/ws-150/investigations/missing/finish",
            json={"status": "completed", "completion_reason": "Concluída."},
        )
        non_terminal = client.post(
            "/api/workspace/ws-150/investigations/investigation-150/finish",
            json={"status": "open", "completion_reason": "Ainda aberta."},
        )
    finally:
        app.dependency_overrides.clear()

    assert forbidden.status_code == 403
    assert missing.status_code == 404
    assert non_terminal.status_code == 422
